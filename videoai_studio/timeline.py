"""Modèle de timeline multipiste, non destructif et sérialisable en JSON.

Une timeline contient des pistes (video / audio / text / effect) ; chaque clip
référence le média SOURCE et des bornes in/out : les fichiers originaux ne
sont jamais modifiés.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


def _uid() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Effect:
    type: str                      # zoom, shake, fade, flash, freeze, speed, reverse, crop, gain...
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"type": self.type, "params": self.params}

    @staticmethod
    def from_dict(d: dict) -> "Effect":
        return Effect(d.get("type", ""), dict(d.get("params", {})))


@dataclass
class Clip:
    id: str
    track_id: str
    src: str                       # chemin média ou "sfx:<nom>" pour les effets sonores
    start: float                   # position sur la timeline (s)
    src_in: float = 0.0            # in dans la source (s)
    src_out: float = 0.0           # out dans la source (s)
    effects: list[Effect] = field(default_factory=list)
    label: str = ""
    kind: str = "video"            # video | audio | text | sfx | image

    @property
    def duration(self) -> float:
        return max(0.0, self.src_out - self.src_in)

    @property
    def end(self) -> float:
        return self.start + self.duration

    def overlaps(self, t0: float, t1: float) -> bool:
        return self.start < t1 and self.end > t0

    def to_dict(self) -> dict:
        return {"id": self.id, "track_id": self.track_id, "src": self.src,
                "start": self.start, "src_in": self.src_in, "src_out": self.src_out,
                "effects": [e.to_dict() for e in self.effects],
                "label": self.label, "kind": self.kind}

    @staticmethod
    def from_dict(d: dict) -> "Clip":
        return Clip(id=d.get("id") or _uid(), track_id=d.get("track_id", "v1"),
                    src=d.get("src", ""), start=float(d.get("start", 0.0)),
                    src_in=float(d.get("src_in", 0.0)), src_out=float(d.get("src_out", 0.0)),
                    effects=[Effect.from_dict(e) for e in d.get("effects", [])],
                    label=d.get("label", ""), kind=d.get("kind", "video"))


@dataclass
class Track:
    id: str
    kind: str                      # video | audio | text | effect
    name: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "name": self.name}

    @staticmethod
    def from_dict(d: dict) -> "Track":
        return Track(d.get("id", "v1"), d.get("kind", "video"), d.get("name", ""))


@dataclass
class Timeline:
    tracks: list[Track] = field(default_factory=lambda: [
        Track("v1", "video", "Vidéo 1"),
        Track("t1", "text", "Textes"),
        Track("a1", "audio", "Audio 1"),
        Track("a2", "audio", "Audio 2 (musique/SFX)"),
    ])
    clips: list[Clip] = field(default_factory=list)
    fps: float = 30.0
    width: int = 1920
    height: int = 1080

    def track(self, track_id: str) -> Track | None:
        return next((t for t in self.tracks if t.id == track_id), None)

    def clips_on(self, track_id: str) -> list[Clip]:
        return sorted((c for c in self.clips if c.track_id == track_id),
                      key=lambda c: c.start)

    def clips_between(self, t0: float, t1: float) -> list[Clip]:
        return [c for c in self.clips if c.overlaps(t0, t1)]

    def duration(self) -> float:
        return max((c.end for c in self.clips), default=0.0)

    def add(self, clip: Clip) -> Clip:
        self.clips.append(clip)
        return clip

    def remove(self, clip_id: str) -> Clip | None:
        for i, c in enumerate(self.clips):
            if c.id == clip_id:
                return self.clips.pop(i)
        return None

    def move(self, clip_id: str, new_start: float, track_id: str | None = None) -> bool:
        c = self.get(clip_id)
        if not c:
            return False
        c.start = max(0.0, new_start)
        if track_id and self.track(track_id):
            c.track_id = track_id
        return True

    def trim(self, clip_id: str, edge: str, delta: float,
             src_limit: tuple[float, float] | None = None) -> bool:
        """edge: 'in' ou 'out'. delta en secondes sur la timeline."""
        c = self.get(clip_id)
        if not c:
            return False
        if edge == "in":
            new_in = c.src_in + delta
            new_start = c.start + delta
            if new_in < 0 or new_start < 0 or delta >= c.duration:
                return False
            if src_limit and new_in < src_limit[0]:
                return False
            c.src_in, c.start = new_in, new_start
        else:
            new_out = c.src_out + delta
            if delta <= -c.duration:
                return False
            if src_limit and new_out > src_limit[1]:
                new_out = src_limit[1]
            c.src_out = new_out
        return True

    def split(self, t: float, track_id: str | None = None) -> int:
        """Coupe les clips sous l'instant t. Retourne le nombre de coupes."""
        n = 0
        for c in [c for c in self.clips
                  if (track_id is None or c.track_id == track_id)
                  and c.start + 0.02 < t < c.end - 0.02]:
            right = Clip(id=_uid(), track_id=c.track_id, src=c.src, start=t,
                         src_in=c.src_in + (t - c.start), src_out=c.src_out,
                         effects=[Effect.from_dict(e.to_dict()) for e in c.effects],
                         label=c.label, kind=c.kind)
            c.src_out = c.src_in + (t - c.start)
            self.clips.append(right)
            n += 1
        return n

    def get(self, clip_id: str) -> Clip | None:
        return next((c for c in self.clips if c.id == clip_id), None)

    def clone(self) -> "Timeline":
        return Timeline.from_dict(self.to_dict())

    def to_dict(self) -> dict:
        return {"fps": self.fps, "width": self.width, "height": self.height,
                "tracks": [t.to_dict() for t in self.tracks],
                "clips": [c.to_dict() for c in self.clips]}

    @staticmethod
    def from_dict(d: dict) -> "Timeline":
        default_tracks = [Track(t.id, t.kind, t.name).to_dict()
                          for t in Timeline().tracks]
        tl = Timeline(fps=float(d.get("fps", 30.0)),
                      width=int(d.get("width", 1920)), height=int(d.get("height", 1080)))
        tl.tracks = [Track.from_dict(t) for t in d.get("tracks", default_tracks)]
        tl.clips = [Clip.from_dict(c) for c in d.get("clips", [])]
        return tl

    def snapshot(self) -> dict:
        return self.to_dict()
