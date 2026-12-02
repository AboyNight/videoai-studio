"""Mode Shorts : transformer une vidéo longue en plusieurs Shorts 9:16.

La sélection privilégie la qualité narrative (phrase complète, hook,
informations concrètes, révélation) et pas seulement le volume sonore.
Chaque short est un clip non destructif + plan de recadrage + sous-titres.
"""
from __future__ import annotations

import re
from typing import Any

HOOK_FR = ["incroyable", "attention", "secret", "erreur", "jamais", "toujours",
           "révèle", "voici", "personne ne", "saviez", "astuce", "en fait",
           "problème", "solution", "pourquoi", "comment", "record"]
HOOK_EN = ["amazing", "secret", "mistake", "never", "always", "here's", "nobody",
           "did you know", "trick", "actually", "problem", "solution", "why", "how"]

QUESTION_RE = re.compile(r"\?")
NUMBER_RE = re.compile(r"\b\d+([.,]\d+)?\b")


def _score_text(text: str, energy_fn: Any, t_mid: float,
                hooks: list[str]) -> dict[str, float]:
    low = text.lower()
    words = low.split()
    if len(words) < 4:
        return {"total": 0.0, "hook": 0.0}
    hook = 1.5 * sum(1 for h in hooks if h in low)
    score = hook
    score += 1.0 if QUESTION_RE.search(text) else 0.0
    score += 0.8 * len(NUMBER_RE.findall(text))
    score += min(1.5, len(words) / 18.0)
    if energy_fn:
        e = energy_fn(t_mid)
        score += max(0.0, (e + 40) / 40) * 0.8
    return {"total": score, "hook": hook}


def find_shorts(sentences: list[dict[str, Any]], duration: float, energy_fn: Any,
                targets: list[float] | None = None, count: int = 5,
                language: str = "fr") -> list[dict[str, Any]]:
    """Retourne `count` propositions de Shorts classées (non chevauchantes)."""
    hooks = HOOK_EN if language.startswith("en") else HOOK_FR
    targets = targets or [30.0, 45.0, 60.0]
    proposals: list[dict[str, Any]] = []

    for i, start_sent in enumerate(sentences):
        for target in targets:
            window = [start_sent]
            w_start = start_sent["start"]
            for j in range(i + 1, len(sentences)):
                s = sentences[j]
                if s["end"] - w_start > target * 1.15:
                    break
                window.append(s)
                if s["end"] - w_start >= target * 0.7:
                    w_end = s["end"]
                    if not all(x.get("text", "").strip() for x in window):
                        continue
                    head = _score_text(window[0].get("text", ""), energy_fn,
                                       window[0]["start"], hooks)
                    tail = _score_text(window[-1].get("text", ""), energy_fn,
                                       window[-1]["start"], hooks)
                    body = sum(_score_text(s.get("text", ""), energy_fn,
                                           (s["start"] + s["end"]) / 2, hooks)["total"]
                               for s in window[1:-1]) / max(1, len(window) - 2)
                    fit = 1.0 - abs((w_end - w_start) - target) / target
                    total = head["total"] * 2.0 + body + tail["total"] + fit * 1.5
                    proposals.append({
                        "start": w_start, "end": w_end,
                        "duration": round(w_end - w_start, 2),
                        "score": round(total, 3),
                        "title": window[0].get("text", "")[:60],
                        "reason": ("hook fort" if head["hook"] > 0 else
                                   "énergie/clarté") +
                                  (", fin de phrase propre" if tail else ""),
                        "sentences": window,
                    })

    proposals.sort(key=lambda p: p["score"], reverse=True)
    chosen: list[dict[str, Any]] = []
    for p in proposals:
        if all(p["end"] <= c["start"] or p["start"] >= c["end"] for c in chosen):
            subs = [{"start": s["start"], "end": s["end"], "text": s.get("text", ""),
                     "words": s.get("words", [])} for s in p.pop("sentences")]
            p["subtitles"] = subs
            chosen.append(p)
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda p: p["score"], reverse=True)
    return chosen


def short_plan(src: str, short: dict[str, Any],
               reframe_plan: list[dict[str, float]] | None = None) -> dict[str, Any]:
    """Décrit un short prêt à exporter (clip + recadrage 9:16 + sous-titres)."""
    subs = short.get("subtitles", [])
    t0 = short["start"]
    subs = [dict(s, start=s["start"] - t0, end=s["end"] - t0) for s in subs]
    return {"src": src, "start": short["start"], "end": short["end"],
            "duration": short["duration"], "score": short["score"],
            "title": short["title"], "aspect": "9:16",
            "reframe": reframe_plan or [], "subtitles": subs}
