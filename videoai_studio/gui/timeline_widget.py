"""Timeline multipiste interactive (canvas PySide6).

Fonctionnel : zoom, sélection, déplacement (drag), redimensionnement par les
bords (trim), coupe au playhead, suppression, snapping léger, undo/redo
via des snapshots de la timeline.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QSlider, QVBoxLayout,
                               QWidget)

from ..timeline import Clip, Timeline

TRACK_COLORS = {
    "video": QColor("#2d6cdf"),
    "audio": QColor("#2d9e5f"),
    "sfx": QColor("#8a5cd6"),
    "text": QColor("#d69e2d"),
}
TRACK_HEIGHT = 44
HEADER_W = 110


class TimelineWidget(QWidget):
    selection_changed = Signal(str)          # clip id
    timeline_edited = Signal()
    playhead_moved = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timeline: Timeline | None = None
        self.px_per_sec = 40.0
        self.playhead = 0.0
        self.selected_id: str | None = None
        self._drag_mode: str | None = None    # 'move' | 'trim_in' | 'trim_out'
        self._drag_clip: Clip | None = None
        self._drag_origin: dict | None = None
        self._snap_undo: dict | None = None
        self.setMinimumHeight(260)
        self.setMouseTracking(True)

    # --- modèle ------------------------------------------------------------
    def set_timeline(self, tl: Timeline) -> None:
        self.timeline = tl
        self.updateGeometry()
        self.update()

    def duration_px(self) -> int:
        if not self.timeline:
            return 800
        return int((self.timeline.duration() + 10) * self.px_per_sec)

    def x_to_t(self, x: float) -> float:
        return max(0.0, (x - HEADER_W) / self.px_per_sec)

    def t_to_x(self, t: float) -> float:
        return HEADER_W + t * self.px_per_sec

    # --- rendu -------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#14171c"))
        if not self.timeline:
            p.setPen(QColor("#888"))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "Aucune timeline — importez un média puis lancez le montage auto")
            return
        tl = self.timeline
        for row, track in enumerate(tl.tracks):
            y = row * TRACK_HEIGHT
            p.fillRect(QRectF(0, y, HEADER_W - 4, TRACK_HEIGHT - 2), QColor("#1d232b"))
            p.setPen(QColor("#cfd8e3"))
            p.drawText(QRectF(6, y, HEADER_W - 12, TRACK_HEIGHT - 2),
                       Qt.AlignVCenter | Qt.AlignLeft, track.name)
            p.fillRect(QRectF(HEADER_W, y, max(self.width() - HEADER_W, self.duration_px()),
                              TRACK_HEIGHT - 2), QColor("#101418"))
        # clips
        for clip in tl.clips:
            row = next((i for i, t in enumerate(tl.tracks) if t.id == clip.track_id), None)
            if row is None:
                continue
            x0, x1 = self.t_to_x(clip.start), self.t_to_x(clip.end)
            y = row * TRACK_HEIGHT
            color = TRACK_COLORS.get(clip.kind, QColor("#555"))
            rect = QRectF(x0, y + 2, max(4.0, x1 - x0), TRACK_HEIGHT - 6)
            p.setBrush(QBrush(color))
            if clip.id == self.selected_id:
                p.setPen(QPen(QColor("#ffffff"), 2))
            else:
                p.setPen(QPen(color.darker(160), 1))
            p.drawRect(rect)
            p.setPen(QColor("white"))
            label = clip.label or clip.src.rsplit("/", 1)[-1][:24]
            p.drawText(rect.adjusted(4, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, label)
            # effets listés en petit
            if clip.effects:
                p.drawText(rect.adjusted(4, 0, -4, 0),
                           Qt.AlignVCenter | Qt.AlignRight,
                           "fx:" + ",".join(e["type"] for e in clip.effects))
        # règle temporelle
        p.setPen(QColor("#666"))
        step = 1.0 if self.px_per_sec > 25 else 5.0
        t = 0.0
        while self.t_to_x(t) < self.width():
            x = self.t_to_x(t)
            p.drawLine(int(x), 0, int(x), 8)
            p.drawText(int(x) + 2, 14, f"{int(t)}s")
            t += step
        # playhead
        px = self.t_to_x(self.playhead)
        p.setPen(QPen(QColor("#ff5252"), 2))
        p.drawLine(int(px), 0, int(px), len(tl.tracks) * TRACK_HEIGHT)

    def wheelEvent(self, e) -> None:  # noqa: N802
        if e.modifiers() & Qt.ControlModifier:
            factor = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.px_per_sec = min(400.0, max(4.0, self.px_per_sec * factor))
            self.update()
        else:
            self.scroll(e.angleDelta().y() // 2)
        self.update()

    def scroll(self, dx: int) -> None:
        self.px_per_sec = self.px_per_sec  # zoom déjà géré ; scroll natif minimal

    # --- interactions ------------------------------------------------------
    def mousePressEvent(self, e: object) -> None:  # noqa: N802
        if not self.timeline:
            return
        pos: QPointF = e.position()
        if pos.x() < HEADER_W:
            return
        t = self.x_to_t(pos.x())
        if e.button() == Qt.MiddleButton or (e.modifiers() & Qt.AltModifier):
            self.playhead = t
            self.playhead_moved.emit(t)
            self.update()
            return
        hit, edge = self._hit_test(t, pos.y())
        if hit is None:
            self.selected_id = None
            self.selection_changed.emit("")
            self.playhead = t
            self.playhead_moved.emit(t)
        else:
            self.selected_id = hit.id
            self.selection_changed.emit(hit.id)
            self._drag_clip = hit
            self._snap_undo = self.timeline.snapshot()
            if edge == "in":
                self._drag_mode = "trim_in"
            elif edge == "out":
                self._drag_mode = "trim_out"
            else:
                self._drag_mode = "move"
            self._drag_origin = {"t": t, "start": hit.start,
                                 "src_in": hit.src_in, "src_out": hit.src_out}
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self.timeline:
            return
        pos = e.position()
        t = self.x_to_t(pos.x())
        if self._drag_clip is None or self._drag_origin is None:
            hit, edge = self._hit_test(t, pos.y())
            if hit:
                cursor = (Qt.SizeHorCursor if edge else Qt.OpenHandCursor)
                self.setCursor(cursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            return
        c, o = self._drag_clip, self._drag_origin
        dt = t - o["t"]
        if self._drag_mode == "move":
            self.timeline.move(c.id, max(0.0, o["start"] + dt))
        elif self._drag_mode == "trim_in":
            self.timeline.trim(c.id, "in", dt)
        elif self._drag_mode == "trim_out":
            self.timeline.trim(c.id, "out", dt)
        self.update()

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        if self._drag_clip is not None:
            self._drag_clip = None
            self._drag_mode = None
            self.timeline_edited.emit()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if not self.timeline:
            return
        pos = e.position()
        if pos.x() >= HEADER_W:
            self.playhead = self.x_to_t(pos.x())
            self.playhead_moved.emit(self.playhead)
            self.update()

    def _hit_test(self, t: float, y: float) -> tuple[Clip | None, str | None]:
        if not self.timeline:
            return None, None
        row = int(y // TRACK_HEIGHT)
        if row < 0 or row >= len(self.timeline.tracks):
            return None, None
        track = self.timeline.tracks[row]
        for c in self.timeline.clips_on(track.id):
            x0, x1 = self.t_to_x(c.start), self.t_to_x(c.end)
            t0, t1 = self.x_to_t(x0), self.x_to_t(x1)
            if t0 <= t <= t1:
                edge_px = 6 / self.px_per_sec
                if t - t0 < edge_px:
                    return c, "in"
                if t1 - t < edge_px:
                    return c, "out"
                return c, None
        return None, None

    # --- actions (raccourcis appelées par la fenêtre principale) -----------
    def undo_snapshot(self) -> dict | None:
        return self._snap_undo

    def selected(self) -> Clip | None:
        return self.timeline.get(self.selected_id) if self.timeline else None

    def split_at_playhead(self) -> int:
        if self.timeline:
            n = self.timeline.split(self.playhead)
            if n:
                self.timeline_edited.emit()
                self.update()
            return n
        return 0

    def delete_selected(self) -> bool:
        if self.timeline and self.selected_id:
            if self.timeline.remove(self.selected_id):
                self.selected_id = None
                self.timeline_edited.emit()
                self.update()
                return True
        return False

    def push_undo(self, undo_stack: list, redo_stack: list) -> None:
        if self.timeline:
            undo_stack.append(self.timeline.snapshot())
            redo_stack.clear()


class TimelinePanel(QWidget):
    """Timeline + barre d'outils (zoom, coupe, suppression)."""

    def __init__(self, widget: TimelineWidget):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.lbl = QLabel("Timeline — Ctrl+molette : zoom | clic droit des clips : trim | Alt+clic : playhead")
        bar.addWidget(self.lbl)
        bar.addStretch(1)
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(4, 200)
        self.zoom.setValue(40)
        self.zoom.setMaximumWidth(220)
        self.zoom.valueChanged.connect(lambda v: setattr(widget, "px_per_sec", float(v)) or widget.update())
        bar.addWidget(QLabel("Zoom"))
        bar.addWidget(self.zoom)
        lay.addLayout(bar)
        lay.addWidget(widget)
