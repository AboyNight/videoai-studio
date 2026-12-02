"""Transcription locale avec faster-whisper (CPU int8, GPU optionnel).

Modèles chargés à la demande et libérés après usage. Par défaut le modèle est
choisi selon le profil matériel : tiny/base sur PC faible, small sinon.
"""
from __future__ import annotations

import gc
import logging
from typing import Any, Callable

from .hw import Hardware

log = logging.getLogger(__name__)

_PROGRESS: dict[str, Any] = {}

MODEL_SUGGESTION = {"low": "base", "balanced": "small", "high": "medium"}


class WhisperEngine:
    """Moteur de transcription paresseux et détachable (libère la RAM)."""

    def __init__(self):
        self._model = None
        self._model_name: str | None = None

    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self, model: str = "auto", hw: Hardware | None = None) -> str:
        from faster_whisper import WhisperModel
        if model == "auto":
            model = MODEL_SUGGESTION.get(hw.profile if hw else "balanced", "small")
        if self._model is not None and self._model_name == model:
            return model
        self.unload()
        log.info("Chargement du modèle whisper '%s' (CPU int8)...", model)
        self._model = WhisperModel(model, device="cpu", compute_type="int8")
        self._model_name = model
        return model

    def unload(self) -> None:
        self._model = None
        self._model_name = None
        gc.collect()

    def transcribe(self, path: str, language: str | None = None,
                   progress: Callable[[float], None] | None = None) -> dict[str, Any]:
        """Retourne {'language': str, 'segments': [ {start,end,text,words:[...]} ]}."""
        if self._model is None:
            raise RuntimeError("WhisperEngine.load() doit être appelé avant transcribe()")
        segments_iter, info = self._model.transcribe(
            path, language=language, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            word_timestamps=True, beam_size=1,
        )
        segments: list[dict[str, Any]] = []
        segs = list(segments_iter)
        total = max(1e-6, info.duration)
        for i, seg in enumerate(segs):
            words = []
            for w in (seg.words or []):
                words.append({"start": float(w.start), "end": float(w.end),
                              "word": w.word.strip()})
            segments.append({"start": float(seg.start), "end": float(seg.end),
                             "text": seg.text.strip(), "words": words})
            if progress:
                progress(min(1.0, seg.end / total))
        return {"language": info.language or "fr",
                "language_probability": float(getattr(info, "language_probability", 0.0)),
                "segments": segments}


def segments_to_sentences(tr: dict[str, Any]) -> list[dict[str, Any]]:
    """Reconstruit des phrases (pour couper proprement le discours)."""
    sentences: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for seg in tr.get("segments", []):
        for w in seg.get("words", []) or [{"start": seg["start"], "end": seg["end"],
                                          "word": seg["text"]}]:
            if cur is None:
                cur = {"start": w["start"], "end": w["end"], "words": [], "text": ""}
            cur["words"].append(w)
            cur["text"] += (" " if cur["text"] else "") + w["word"]
            cur["end"] = w["end"]
            if w["word"].rstrip().endswith((".", "!", "?", "…")):
                sentences.append(cur)
                cur = None
    if cur:
        sentences.append(cur)
    return sentences
