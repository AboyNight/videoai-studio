"""Pipeline : orchestrateur d'analyse et de montage, exécution en arrière-plan.

Toutes les opérations lourdes (transcription, détection de scènes, montage
auto, export) tournent dans un ThreadPool : l'interface ne se bloque jamais.
Chaque étape émet une progression (0..1) et un message.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

from . import autoedit, media, scenes as scenes_mod, shorts as shorts_mod
from .audio_analysis import (detect_silences, energy_at, rms_curve, speech_regions)
from .config import Config
from .ffmpeg_tools import probe_summary
from .hw import Hardware
from .transcription import WhisperEngine, segments_to_sentences

log = logging.getLogger(__name__)

ProgressCb = Callable[[float, str], None]


@dataclass
class Analysis:
    src: str
    info: dict = field(default_factory=dict)
    transcription: dict | None = None
    sentences: list[dict] = field(default_factory=list)
    energy: tuple = field(default_factory=tuple)   # (times, db)
    silences: list[dict] = field(default_factory=list)
    scenes: list[dict] = field(default_factory=list)
    language: str = "fr"

    def energy_fn(self) -> Callable[[float], float]:
        times, db = self.energy
        return lambda t: energy_at(times, db, t)

    def to_dict(self) -> dict:
        return {"src": self.src, "info": self.info,
                "transcription": self.transcription, "sentences": self.sentences,
                "energy_times": self.energy[0].tolist() if len(self.energy) else [],
                "energy_db": self.energy[1].tolist() if len(self.energy) else [],
                "silences": self.silences, "scenes": self.scenes,
                "language": self.language}


class Studio:
    """API principale : analyse, montage auto, shorts, exports."""

    def __init__(self, cfg: Config, hw: Hardware, progress: ProgressCb | None = None):
        self.cfg = cfg
        self.hw = hw
        self.progress = progress or (lambda p, m: None)
        self.whisper = WhisperEngine()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="videoai")
        settings = cfg.load()
        self.remove_fillers = True
        self.fillers = settings.get("fillers", autoedit.FILLERS_FR_EN)

    # --- analyse -----------------------------------------------------------
    def analyze(self, src: str, do_transcribe: bool = True,
                model: str = "auto", progress: ProgressCb | None = None) -> Analysis:
        if progress:
            self.progress = progress
        an = Analysis(src=src)
        self.progress(0.02, "Sonde du média...")
        an.info = probe_summary(src)
        duration = an.info.get("duration", 0.0)

        self.progress(0.08, "Courbe d'énergie audio...")
        samples = None
        from .audio_analysis import decode_audio
        try:
            samples = decode_audio(src)
            an.energy = rms_curve(samples)
        except Exception as exc:
            log.warning("décodage audio impossible: %s", exc)
            an.energy = (np_zeros(), np_zeros())

        self.progress(0.2, "Détection des silences...")
        settings = self.cfg.load()
        an.silences = detect_silences(src, settings.get("silence_thresh_db", -35.0),
                                      settings.get("silence_min_dur", 0.45)) \
            if an.info.get("has_audio") else []

        self.progress(0.35, "Détection de scènes...")
        an.scenes = scenes_mod.detect_scenes(src)

        if do_transcribe and an.info.get("has_audio"):
            self.progress(0.45, "Transcription IA (faster-whisper)...")
            chosen = self.whisper.load(model, self.hw)
            log.info("Modèle whisper: %s", chosen)

            def p(f: float) -> None:
                self.progress(0.45 + 0.45 * f, f"Transcription IA ({int(f * 100)} %)")

            an.transcription = self.whisper.transcribe(
                src, language=settings.get("language"), progress=p)
            an.language = an.transcription.get("language", "fr")
            an.sentences = segments_to_sentences(an.transcription)
            self.whisper.unload()
            self.progress(0.95, "Transcription terminée, mémoire libérée.")
        else:
            an.language = "fr"
        self.progress(1.0, "Analyse terminée")
        return an

    # --- montage auto ------------------------------------------------------
    def auto_edit(self, an: Analysis, template_name: str = "youtube_dyn",
                  ranges: list | None = None) -> tuple:
        from . import templates
        tpl = template_name if isinstance(template_name, dict) \
            else templates.get(self.cfg.root, template_name)
        settings = self.cfg.load()
        sregions = speech_regions(*an.energy) if len(an.energy[0]) else []
        tl, stats = autoedit.auto_edit(
            src=an.src, duration=an.info.get("duration", 0.0),
            fps=an.info.get("fps", 30.0), width=an.info.get("width", 1920),
            height=an.info.get("height", 1080), transcription=an.transcription,
            speech_regions=sregions, energy_fn=an.energy_fn(), scenes=an.scenes,
            template=tpl, ranges=ranges,
            cfg={"remove_fillers": self.remove_fillers, "fillers": self.fillers})
        return tl, stats

    # --- shorts ------------------------------------------------------------
    def make_shorts(self, an: Analysis, targets: list[float] | None = None,
                    count: int = 5) -> list[dict]:
        if not an.sentences:
            from .transcription import segments_to_sentences
            an.sentences = segments_to_sentences(an.transcription or {"segments": []})
        found = shorts_mod.find_shorts(an.sentences, an.info.get("duration", 0.0),
                                       an.energy_fn(), targets=targets,
                                       count=count, language=an.language)
        plans = []
        for s in found:
            plans.append(shorts_mod.short_plan(an.src, s))
        return plans

    def export_short(self, an: Analysis, plan: dict, out_path: str,
                     reframe_mode: str = "center") -> dict:
        from . import export as export_mod
        if reframe_mode == "intelligent":
            from .reframe import analyze_subject
            seg = an.info.get("duration", 0.0) or 1.0
            full = analyze_subject(an.src, sample_fps=2.0)
            in_plan = [p for p in full if plan["start"] - 0.5 <= p["t"] <= plan["end"] + 0.5]
            plan["reframe"] = [{"t": p["t"] - plan["start"], "cx": p["cx"], "cy": p["cy"]}
                               for p in in_plan]
        return export_mod.render_short(an.src, plan, out_path)

    # --- export ------------------------------------------------------------
    def export(self, an: Analysis, timeline, out_path: str, preset: str,
               container: str = "mp4", prefer_hw: bool = True,
               subs: list[dict] | None = None,
               subtitle_style: str = "youtube_dyn",
               reframe: bool = False) -> dict:
        from . import export as export_mod
        return export_mod.render_timeline(
            src_info=an.info, timeline_dict=timeline.to_dict(), out_path=out_path,
            preset=preset, container=container, prefer_hw=prefer_hw, subs=subs,
            subtitle_style=subtitle_style,
            sfx_dir=str(self.cfg.path("assets", "sfx")), reframe=reframe)

    # --- import ------------------------------------------------------------
    def import_media(self, path: str, progress: ProgressCb | None = None) -> tuple[Any, str | None]:
        if progress:
            self.progress = progress
        item = media.import_media(path)
        proxy = None
        settings = self.cfg.load()
        if media.needs_proxy(item, settings.get("proxy_enabled", "auto")):
            if media.check_space(self.cfg.root, 1.0):
                self.progress(0.0, f"Génération du proxy pour {path}...")
                proxy = media.make_proxy(path, self.cfg.path("cache", "proxies"))
        return item, proxy

    def shutdown(self) -> None:
        self.whisper.unload()
        self._pool.shutdown(wait=False, cancel_futures=True)


def np_zeros():
    import numpy as np
    return np.zeros(0), np.zeros(0)
