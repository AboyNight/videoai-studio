"""Banque d'effets sonores synthétisés localement (numpy) : 100 % libres de
droits, générés à la demande. Aucun asset protégé n'est téléchargé.

Les effets vidéo (zoom, fondu, flash, freeze...) sont décrits par
timeline.Effect et rendus par export.py (filtres FFmpeg).
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100


def _write_wav(path: Path, samples: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(samples, -1.0, 1.0)
    data = (pcm * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)
    return path


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.linspace(0, 1, n)
    a = max(1, int(attack * n))
    env = np.ones(n)
    env[:a] = np.linspace(0, 1, a)
    env *= np.exp(-t / max(decay, 1e-3))
    return env


def synth_whoosh(dur: float = 0.6) -> np.ndarray:
    n = int(dur * SR)
    t = np.linspace(0, dur, n)
    noise = np.random.default_rng(7).standard_normal(n)
    sweep = np.sin(2 * np.pi * (150 + 900 * t / dur) * t)
    mod = np.sin(np.pi * t / dur) ** 2
    return (0.6 * noise + 0.4 * sweep) * mod * 0.7


def synth_impact(dur: float = 0.9) -> np.ndarray:
    n = int(dur * SR)
    t = np.linspace(0, dur, n)
    low = np.sin(2 * np.pi * (70 * np.exp(-t * 3) + 35) * t)
    burst = np.random.default_rng(3).standard_normal(n) * np.exp(-t * 18)
    return (low * _env(n, 0.002, 0.35) + 0.35 * burst) * 0.9


def synth_pop(dur: float = 0.15) -> np.ndarray:
    n = int(dur * SR)
    t = np.linspace(0, dur, n)
    return np.sin(2 * np.pi * 700 * np.exp(-t * 25) * t) * np.exp(-t * 40)


def synth_riser(dur: float = 1.5) -> np.ndarray:
    n = int(dur * SR)
    t = np.linspace(0, dur, n)
    f = 200 * (2 ** (t / dur * 2))
    phase = 2 * np.pi * np.cumsum(f) / SR
    noise = np.random.default_rng(11).standard_normal(n) * (t / dur)
    return (0.5 * np.sin(phase) + 0.3 * noise) * (t / dur) * 0.8


SYNTHS = {"whoosh": synth_whoosh, "impact": synth_impact, "pop": synth_pop,
          "riser": synth_riser}


def ensure_sfx(sfx_dir: str | Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, fn in SYNTHS.items():
        p = Path(sfx_dir) / f"{name}.wav"
        if not p.exists():
            _write_wav(p, fn())
        out[name] = str(p)
    return out


def synth_to_path(name: str, sfx_dir: str | Path) -> str:
    paths = ensure_sfx(sfx_dir)
    if name not in paths:
        raise KeyError(f"SFX inconnu: {name} (disponibles: {sorted(paths)})")
    return paths[name]
