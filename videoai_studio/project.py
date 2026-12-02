"""Format projet .vproj : JSON lisible et documenté (docs/FORMAT_PROJET.md).

Sauvegarde automatique + récupération après crash : un fichier
<projet>.autosave.vproj est écrit régulièrement ; à l'ouverture, si
l'autosave est plus récent que la sauvegarde manuelle, il est utilisé.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import PROJECT_EXT
from .timeline import Timeline

log = logging.getLogger(__name__)

FORMAT_VERSION = 1


@dataclass
class MediaItem:
    path: str
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 30.0
    has_audio: bool = True

    def to_dict(self) -> dict:
        return vars(self)

    @staticmethod
    def from_dict(d: dict) -> "MediaItem":
        return MediaItem(d.get("path", ""), float(d.get("duration", 0.0)),
                         int(d.get("width", 0)), int(d.get("height", 0)),
                         float(d.get("fps", 30.0)), bool(d.get("has_audio", True)))


@dataclass
class Project:
    name: str = "Nouveau projet"
    media: list[MediaItem] = field(default_factory=list)
    timeline: Timeline = field(default_factory=Timeline)
    subtitles: list[dict[str, Any]] = field(default_factory=list)
    subtitle_style: str = "youtube_dyn"
    template: str = "youtube_dyn"
    export_settings: dict[str, Any] = field(default_factory=lambda: {
        "preset": "youtube_1080p", "container": "mp4", "prefer_hw": True})
    created: str = ""
    modified: str = ""
    version: int = FORMAT_VERSION
    path: Path | None = None

    def add_media(self, item: MediaItem) -> None:
        if not any(m.path == item.path for m in self.media):
            self.media.append(item)

    def touch(self) -> None:
        self.modified = datetime.now().isoformat(timespec="seconds")

    def to_dict(self) -> dict:
        return {"format": "videoai-project", "version": self.version,
                "name": self.name, "created": self.created, "modified": self.modified,
                "template": self.template, "subtitle_style": self.subtitle_style,
                "media": [m.to_dict() for m in self.media],
                "timeline": self.timeline.to_dict(),
                "subtitles": self.subtitles,
                "export_settings": self.export_settings}

    @staticmethod
    def from_dict(d: dict, path: Path | None = None) -> "Project":
        p = Project(name=d.get("name", "Projet"), path=path)
        p.version = int(d.get("version", 1))
        p.created = d.get("created", "")
        p.modified = d.get("modified", "")
        p.template = d.get("template", "youtube_dyn")
        p.subtitle_style = d.get("subtitle_style", "youtube_dyn")
        p.media = [MediaItem.from_dict(m) for m in d.get("media", [])]
        p.timeline = Timeline.from_dict(d.get("timeline", {}))
        p.subtitles = list(d.get("subtitles", []))
        p.export_settings = dict(d.get("export_settings", {}))
        return p

    def save(self, path: str | Path | None = None) -> Path:
        target = Path(path) if path else self.path
        if target is None:
            raise ValueError("Chemin de projet requis")
        self.touch()
        target = Path(target)
        if target.suffix != PROJECT_EXT:
            target = target.with_suffix(PROJECT_EXT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
                          encoding="utf-8")
        self.path = target
        autosave = target.with_suffix(".autosave" + PROJECT_EXT)
        if autosave.exists():
            autosave.unlink()
        return target

    def autosave(self) -> Path | None:
        if self.path is None:
            return None
        target = self.path.with_suffix(".autosave" + PROJECT_EXT)
        target.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
                          encoding="utf-8")
        return target

    @staticmethod
    def load(path: str | Path) -> "Project":
        path = Path(path)
        main = path.with_suffix(PROJECT_EXT)
        autosave = path.with_suffix(".autosave" + PROJECT_EXT)
        recovered = False
        if autosave.exists() and main.exists() and path in (main, autosave):
            if autosave.stat().st_mtime > main.stat().st_mtime:
                log.info("Autosave plus récent détecté: %s", autosave.name)
                recovered = True
                data = json.loads(autosave.read_text(encoding="utf-8"))
            else:
                data = json.loads(main.read_text(encoding="utf-8"))
        else:
            source = path if path.exists() else main
            data = json.loads(source.read_text(encoding="utf-8"))
        proj = Project.from_dict(data, path=main if main.exists() else path)
        proj.recovered_from_autosave = recovered
        return proj

    def missing_media(self) -> list[str]:
        return [m.path for m in self.media if not Path(m.path).exists()]
