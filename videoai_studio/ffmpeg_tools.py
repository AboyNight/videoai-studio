"""Localisation et exécution de FFmpeg/ffprobe, sonde de médias.

Ordre de recherche : variable d'environnement, PATH système, binaires
embarqués (tools/bin), paquets pip de secours (static_ffmpeg / imageio-ffmpeg).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .config import APP_ROOT

_cached: tuple[str | None, str | None] = (None, None)


def _candidates(name: str) -> list[str]:
    cands = []
    env = os.environ.get("VIDEOAI_FFMPEG_DIR")
    if env:
        cands.append(str(Path(env) / f"{name}.exe"))
        cands.append(str(Path(env) / name))
    for base in (APP_ROOT / "tools" / "bin", Path("E:/VideoAI_Studio/tools/bin"),
                 Path("C:/ffmpeg/bin")):
        cands.append(str(base / f"{name}.exe"))
        cands.append(str(base / name))
    found = shutil.which(name)
    if found:
        cands.append(found)
    return cands


def find_ffmpeg() -> str | None:
    global _cached
    if _cached[0]:
        return _cached[0]
    for c in _candidates("ffmpeg"):
        if c and Path(c).exists():
            _cached = (c, _cached[1])
            return c
    try:
        from static_ffmpeg import run as sfr
        ff, _ = sfr.get_or_fetch_platform_executables_else_raise()
        _cached = (ff, _cached[1])
        return ff
    except Exception:
        pass
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        _cached = (ff, _cached[1])
        return ff
    except Exception:
        return None


def find_ffprobe() -> str | None:
    global _cached
    if _cached[1]:
        return _cached[1]
    for c in _candidates("ffprobe"):
        if c and Path(c).exists():
            _cached = (_cached[0], c)
            return c
    try:
        from static_ffmpeg import run as sfr
        _, fp = sfr.get_or_fetch_platform_executables_else_raise()
        _cached = (_cached[0], fp)
        return fp
    except Exception:
        return None


def run(cmd: list[str], timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def probe(path: str | Path) -> dict[str, Any]:
    ff = find_ffprobe()
    if not ff:
        raise RuntimeError("ffprobe introuvable : installez FFmpeg (voir docs/INSTALL.md)")
    r = run([ff, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)])
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe a échoué sur {path}: {r.stderr[:400]}")
    return json.loads(r.stdout)


def probe_summary(path: str | Path) -> dict[str, Any]:
    """Informations essentielles, sans charger la vidéo en RAM."""
    info = probe(path)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    out: dict[str, Any] = {
        "path": str(path),
        "duration": float(info.get("format", {}).get("duration", 0.0) or 0.0),
        "size_mb": round(int(info.get("format", {}).get("size", 0) or 0) / 1e6, 2),
        "has_video": v is not None,
        "has_audio": a is not None,
    }
    if v:
        fps = v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1"
        try:
            num, den = fps.split("/")
            out["fps"] = float(num) / float(den or 1)
        except (ValueError, ZeroDivisionError):
            out["fps"] = 30.0
        out["width"], out["height"] = int(v.get("width", 0)), int(v.get("height", 0))
    if a:
        out["sample_rate"] = int(a.get("sample_rate", 48000))
        out["channels"] = int(a.get("channels", 2))
    return out


def list_encoders(ffmpeg: str | None = None) -> list[str]:
    ff = ffmpeg or find_ffmpeg()
    if not ff:
        return []
    try:
        out = run([ff, "-hide_banner", "-encoders"], timeout=30).stdout
        return [ln.split()[1] for ln in out.splitlines()
                if ln.startswith(" V") or ln.startswith(" A")]
    except Exception:
        return []
