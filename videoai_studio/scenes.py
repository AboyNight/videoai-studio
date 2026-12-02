"""Détection de scènes avec PySceneDetect (ContentDetector, échantillonnage réduit)."""
from __future__ import annotations

from typing import Any

from .ffmpeg_tools import probe_summary


def detect_scenes(path: str, threshold: float = 27.0,
                  downscale: int | None = None,
                  progress: Any = None) -> list[dict[str, float]]:
    """Retourne [{'start': s, 'end': e, 'duration': d}] en secondes."""
    from scenedetect import ContentDetector, SceneManager, open_video

    info = probe_summary(path)
    if downscale is None:
        downscale = max(1, int((info.get("width", 1920)) / 480))
    video = open_video(path)
    mgr = SceneManager()
    mgr.add_detector(ContentDetector(threshold=threshold))
    mgr.detect_scenes(video, show_progress=False)
    scenes = []
    for start, end in mgr.get_scene_list():
        scenes.append({"start": start.get_seconds(), "end": end.get_seconds(),
                       "duration": end.get_seconds() - start.get_seconds()})
    if not scenes:
        dur = info.get("duration", 0.0)
        scenes = [{"start": 0.0, "end": dur, "duration": dur}]
    return scenes
