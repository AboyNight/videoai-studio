"""Gestion des médias : import, sonde, proxies pour vidéos lourdes.

Un proxy (H.264 basse résolution) est généré uniquement si la source dépasse
un seuil de résolution — la timeline et l'IA analysent le proxy, l'export
utilise toujours les fichiers originaux (non destructif).
"""
from __future__ import annotations

import shutil
from pathlib import Path

from .ffmpeg_tools import find_ffmpeg, probe_summary, run
from .project import MediaItem

PROXY_MIN_HEIGHT = 1440
PROXY_HEIGHT = 720


def import_media(path: str | Path) -> MediaItem:
    info = probe_summary(path)
    return MediaItem(path=str(Path(path).resolve()),
                     duration=info.get("duration", 0.0),
                     width=info.get("width", 0), height=info.get("height", 0),
                     fps=info.get("fps", 30.0), has_audio=info.get("has_audio", False))


def needs_proxy(item: MediaItem, enabled: str = "auto") -> bool:
    if enabled == "off":
        return False
    if enabled == "on":
        return True
    return item.height >= PROXY_MIN_HEIGHT


def make_proxy(src: str | Path, cache_dir: str | Path,
               height: int = PROXY_HEIGHT) -> str | None:
    """Proxy H.264 très rapide ; ne remplace jamais la source dans l'export."""
    ff = find_ffmpeg()
    src = Path(src)
    out = Path(cache_dir) / f"{src.stem}_proxy.mp4"
    if out.exists() and out.stat().st_size > 0:
        return str(out)
    r = run([ff, "-y", "-v", "error", "-i", str(src),
             "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "28", "-c:a", "aac", "-b:a", "96k", str(out)], timeout=7200)
    if r.returncode == 0:
        return str(out)
    return None


def disk_free_gb(path: str | Path) -> float:
    total, used, free = shutil.disk_usage(path)
    return free / 1024**3


def check_space(path: str | Path, needed_gb: float = 1.0) -> bool:
    return disk_free_gb(path) >= needed_gb
