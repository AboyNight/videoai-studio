"""Montage automatique intelligent.

Entrées : média, transcription, courbe d'énergie, silences, scènes, template.
Sortie : une Timeline (non destructive) avec :
- suppression des silences (frontières alignées sur les frontières de mots) ;
- suppression optionnelle des hésitations (« euh », « hmm »...) ;
- rythme adapté à l'énergie locale (les passages calmes gardent plus d'air) ;
- zooms « punch-in » sur les passages dynamiques ;
- transitions aux coupes de scènes ;
- effets sonores synchronisés ;
- textes de chapitre aux grandes pauses.
"""
from __future__ import annotations

import logging
from typing import Any

from .effects import SYNTHS
from .timeline import Clip, Effect, Timeline, _uid

log = logging.getLogger(__name__)

FILLERS_FR_EN = ["euh", "euhh", "heu", "hmm", "hum", "ben", "bah", "uh", "um", "erm"]


def _is_filler(word: str, fillers: list[str]) -> bool:
    return word.strip(" .,!?;:…'’\"-").lower() in {f.lower() for f in fillers}


def speech_chunks(transcription: dict[str, Any] | None,
                  speech_regions: list[dict[str, float]],
                  duration: float) -> list[dict[str, float]]:
    """Chunks de parole : depuis la transcription si dispo, sinon l'énergie."""
    if transcription and transcription.get("segments"):
        return [{"start": s["start"], "end": s["end"],
                 "text": s.get("text", ""), "words": s.get("words", [])}
                for s in transcription["segments"]]
    return [{**r, "text": "", "words": []} for r in speech_regions]


def keep_ranges(chunks: list[dict], duration: float,
                remove_fillers: bool = False, fillers: list[str] | None = None,
                min_gap: float = 0.30, pad: float = 0.12,
                pacing_strength: float = 0.6,
                energy_fn: Any = None) -> list[dict[str, float]]:
    """Plages à conserver, alignées sur les frontières de mots.

    On ne coupe jamais au milieu d'un mot : la borne de coupe est la fin du
    dernier mot avant un silence, ajustée selon le rythme local.
    """
    fillers = fillers if fillers is not None else FILLERS_FR_EN
    ranges: list[dict[str, float]] = []
    prev_end = 0.0

    def keep_pause(gap: float, energy: float) -> float:
        """Air conservé après la parole : plus grand sur un passage calme."""
        base = max(0.06, min_gap * (1 - pacing_strength))
        if energy < -35:
            base *= 1.6
        return min(gap, base)

    for i, ch in enumerate(chunks):
        start = max(0.0, float(ch["start"]) - pad)
        end = min(duration, float(ch["end"]) + pad)
        words = list(ch.get("words") or [])
        if remove_fillers and words:
            while words and _is_filler(words[0]["word"], fillers) \
                    and words[0]["end"] - start > pad:
                start = max(start, words[0]["end"])
                words = words[1:]
            while words and _is_filler(words[-1]["word"], fillers) \
                    and end - words[-1]["start"] > pad:
                end = min(end, words[-1]["start"])
                words = words[:-1]
        if end - start < 0.15:
            continue
        if ranges and start - prev_end < min_gap * 0.5:
            ranges[-1]["end"] = end
        else:
            if ranges:
                gap = start - prev_end
                energy = energy_fn((prev_end + start) / 2) if energy_fn else -30.0
                extra = max(0.0, keep_pause(gap, energy) - pad)
                ranges[-1]["end"] = min(prev_end + extra, start - 0.02)
            ranges.append({"start": start, "end": end})
        prev_end = end

    if ranges:
        tail = duration - ranges[-1]["end"]
        if 3.0 < tail < 30.0:
            ranges[-1]["end"] = duration
    return [r for r in ranges if r["end"] - r["start"] > 0.25]


def shorten_ranges(ranges: list[dict[str, float]], energy_fn: Any,
                   target: float) -> list[dict[str, float]]:
    """Version resserrée : retire les plages les moins énergétiques jusqu'à
    atteindre la durée cible. La première plage (l'accroche) est conservée."""
    total = sum(r["end"] - r["start"] for r in ranges)
    if total <= target or len(ranges) <= 1:
        return list(ranges)
    scored = []
    for i, r in enumerate(ranges):
        energy = energy_fn((r["start"] + r["end"]) / 2) if energy_fn else -30.0
        scored.append((energy, i, r))
    keep = [r for r in ranges]
    drop_candidates = sorted(scored, key=lambda s: s[0])[1:]
    for energy, i, r in drop_candidates:
        if total <= target:
            break
        total -= r["end"] - r["start"]
        keep.remove(r)
    return keep


def auto_edit(src: str, duration: float, fps: float, width: int, height: int,
              transcription: dict[str, Any] | None,
              speech_regions: list[dict[str, float]],
              energy_fn: Any, scenes: list[dict[str, float]],
              template: dict[str, Any],
              cfg: dict[str, Any] | None = None,
              ranges: list[dict[str, float]] | None = None) -> tuple[Timeline, dict]:
    """Construit la timeline montée + statistiques de l'analyse.

    ``ranges`` permet d'imposer des plages pré-calculées (ex. version
    raccourcie par l'assistant) au lieu de relancer keep_ranges.
    """
    cfg = cfg or {}
    pacing = template.get("pacing", {})
    if ranges is None:
        ranges = keep_ranges(
            speech_chunks(transcription, speech_regions, duration), duration,
            remove_fillers=cfg.get("remove_fillers", True),
            fillers=cfg.get("fillers", FILLERS_FR_EN),
            pacing_strength=float(pacing.get("strength", 0.6)),
            energy_fn=energy_fn)

    tl = Timeline(fps=fps, width=width, height=height)
    zooms_cfg = template.get("zooms", {})
    sfx_cfg = template.get("sfx", {})
    trans_cfg = template.get("transitions", {})

    t_out = 0.0
    cut_count = 0
    scene_starts = {round(s["start"], 2) for s in scenes}
    stats = {"kept": 0, "removed_s": 0.0, "zooms": 0, "sfx": 0, "texts": 0}

    for i, r in enumerate(ranges):
        dur = r["end"] - r["start"]
        clip = Clip(id=_uid(), track_id="v1", src=src, start=t_out,
                    src_in=r["start"], src_out=r["end"], kind="video",
                    label=f"Plan {i + 1}")
        energy = energy_fn((r["start"] + r["end"]) / 2)
        if zooms_cfg.get("enabled") and energy >= float(zooms_cfg.get("min_energy_db", -28)):
            amount = float(zooms_cfg.get("amount", 0.12)) * \
                min(1.4, max(0.6, energy / -20))
            clip.effects.append(Effect("zoom", {"amount": round(amount, 3),
                                                "dur": round(min(1.2, dur * 0.4), 2),
                                                "dir": "in"}))
            stats["zooms"] += 1
        if trans_cfg.get("enabled") and i > 0 and \
                any(abs(r["start"] - s) < 1.0 for s in scene_starts):
            clip.effects.append(Effect(trans_cfg.get("type", "fade"),
                                       {"dur": float(trans_cfg.get("dur", 0.25))}))
        tl.add(clip)
        t_out += dur
        stats["kept"] += 1
        cut_count += 1

        if sfx_cfg.get("enabled") and cut_count % int(sfx_cfg.get("every_n_cuts", 6)) == 0:
            name = sfx_cfg.get("on_cut", "whoosh")
            if name in SYNTHS:
                tl.add(Clip(id=_uid(), track_id="a2", src=f"sfx:{name}",
                            start=max(0.0, t_out - 0.3), src_in=0.0, src_out=0.5,
                            kind="sfx", label=name))
                stats["sfx"] += 1

        nxt = ranges[i + 1]["start"] if i + 1 < len(ranges) else None
        if nxt is not None and nxt - r["end"] > 2.5:
            tl.add(Clip(id=_uid(), track_id="t1", src="text:Chapitre",
                        start=t_out + 0.2, src_in=0.0, src_out=1.6,
                        kind="text", label="Chapitre"))
            stats["texts"] += 1

    if transcription and ranges and (transcription.get("segments") or []):
        first_text = (transcription["segments"][0].get("text") or "")[:60]
        if first_text:
            tl.add(Clip(id=_uid(), track_id="t1", src=f"text:{first_text}",
                        start=0.0, src_in=0.0,
                        src_out=min(2.5, tl.clips_on("v1")[0].duration),
                        kind="text", label="Titre"))
            stats["texts"] += 1

    stats["removed_s"] = round(max(0.0, duration - t_out), 2)
    stats["duration_out"] = round(t_out, 2)
    return tl, stats
