"""Analyse audio : décoding paresseux par morceaux, courbe d'énergie, silences.

La vidéo n'est jamais chargée entièrement en RAM : on décode l'audio en PCM
mono via un pipe FFmpeg et on calcule des statistiques par fenêtres.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from .ffmpeg_tools import find_ffmpeg, run

SR = 16000


def decode_audio(path: str | Path, sr: int = SR) -> np.ndarray:
    """Décode l'audio en mono float32 (flux, pas de fichier intermédiaire)."""
    ff = find_ffmpeg()
    cmd = [ff, "-v", "error", "-i", str(path), "-vn",
           "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    chunks = []
    while True:
        data = proc.stdout.read(1 << 20)
        if not data:
            break
        chunks.append(np.frombuffer(data, dtype=np.float32))
    proc.wait()
    if proc.returncode != 0:
        err = proc.stderr.read().decode(errors="ignore")[:300]
        raise RuntimeError(f"décodage audio échoué: {err}")
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def rms_curve(samples: np.ndarray, sr: int = SR, hop: float = 0.10,
              win: float = 0.25) -> tuple[np.ndarray, np.ndarray]:
    """Courbe d'énergie (RMS dBFS) : (times, db). Servira au rythme et au scoring."""
    hop_n, win_n = max(1, int(hop * sr)), max(1, int(win * sr))
    if len(samples) < win_n:
        return np.zeros(0), np.zeros(0)
    n = 1 + (len(samples) - win_n) // hop_n
    idx = np.arange(n) * hop_n
    frames = np.lib.stride_tricks.as_strided(
        samples, shape=(n, win_n),
        strides=(samples.strides[0] * hop_n, samples.strides[0])).copy()
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    db = 20.0 * np.log10(rms + 1e-12)
    times = idx / sr
    return times, db


def detect_silences(path: str | Path, thresh_db: float = -35.0,
                    min_dur: float = 0.45) -> list[dict[str, float]]:
    """Silences via le filtre silencedetect de FFmpeg (rapide, low-mem)."""
    ff = find_ffmpeg()
    r = run([ff, "-hide_banner", "-i", str(path), "-vn", "-af",
             f"silencedetect=noise={thresh_db}dB:d={min_dur}",
             "-f", "null", "-"], timeout=1800)
    silences: list[dict[str, float]] = []
    start = None
    for line in (r.stderr or "").splitlines():
        if "silence_start" in line:
            start = float(line.split("silence_start:")[1].split()[0])
        elif "silence_end" in line and start is not None:
            end = float(line.split("silence_end:")[1].split()[0])
            silences.append({"start": start, "end": end, "duration": end - start})
            start = None
    if start is not None:
        silences.append({"start": start, "end": float("inf"), "duration": float("inf")})
    return silences


def loudness(path: str | Path) -> float:
    """Loudness intégré (LUFS) via loudnorm print_format=json."""
    ff = find_ffmpeg()
    r = run([ff, "-hide_banner", "-i", str(path), "-vn", "-af",
             "loudnorm=print_format=json", "-f", "null", "-"], timeout=1800)
    try:
        js = r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1]
        import json as _json
        return float(_json.loads(js).get("input_i", -23.0))
    except (ValueError, AttributeError):
        return -23.0


def energy_at(times: np.ndarray, db: np.ndarray, t: float, half_win: float = 1.0) -> float:
    """Énergie moyenne autour de l'instant t (dB)."""
    if len(times) == 0:
        return -60.0
    m = (times >= t - half_win) & (times <= t + half_win)
    return float(np.mean(db[m])) if m.any() else -60.0


def speech_regions(times: np.ndarray, db: np.ndarray, thresh_db: float = -38.0,
                   min_dur: float = 0.3) -> list[dict[str, float]]:
    """Régions parlées à partir de la courbe d'énergie (fallback sans transcription)."""
    if len(times) == 0:
        return []
    voiced = db > thresh_db
    regions: list[dict[str, float]] = []
    start = None
    hop = times[1] - times[0] if len(times) > 1 else 0.1
    for i, v in enumerate(voiced):
        if v and start is None:
            start = times[i]
        elif not v and start is not None:
            if times[i] - start >= min_dur:
                regions.append({"start": start, "end": times[i]})
            start = None
    if start is not None:
        regions.append({"start": start, "end": times[-1] + hop})
    return regions
