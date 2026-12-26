"""Dual-lane waveform with zoom/pan: video audio (reference) vs dub.

The dub lane is drawn shifted by the offset and scaled by tempo, so its peaks
line up with the video lane exactly when the sync is correct.

Interaction:
  * Left-drag the dub lane .............. set the offset
  * Mouse wheel ......................... zoom in/out (centered on cursor)
  * Shift + wheel  /  scrollbar ......... pan
  * Double-click ....................... reset zoom
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QScrollBar, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from synchron.core.cuts import Part
from synchron.gui import hdwave
from synchron.gui.anim import Transition
from synchron.i18n import ui_text

_CORNER = 12         # radius of the rounded corners (only with WaveColors.around)
_MIN_ZOOM = 1.0
_MAX_ZOOM = 2000.0
_ZOOM_STEP = 1.25
_SCROLL_RES = 10000  # scrollbar integer resolution


def _c(*rgb: int):
    return field(default_factory=lambda: QColor(*rgb))


@dataclass(slots=True)
class WaveColors:
    """The colours of the canvas; the defaults are those of the classic interface."""
    bg: QColor = _c(28, 30, 36)
    grid: QColor = _c(50, 53, 62)
    tick: QColor = _c(95, 100, 110)
    video: QColor = _c(120, 200, 130)       # green-ish reference
    dub: QColor = _c(90, 170, 250)          # blue dub
    offset: QColor = _c(250, 120, 90)
    playhead: QColor = _c(240, 240, 240)
    hover: QColor = _c(220, 220, 80)
    overlap: QColor = _c(240, 166, 58)      # where a part of the dub covers the next one
    around: QColor | None = None            # the window's colour: draws the canvas with rounded corners


class WaveformCanvas(QWidget):
    """The painting surface: two stacked waveforms with a zoomable time window."""

    offsetChanged = Signal(float)  # milliseconds
    viewChanged = Signal()         # zoom or view_start changed

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.setMouseTracking(True)

        self._video_peaks: np.ndarray = np.zeros(0, dtype=np.float32)
        self._video_dur: float = 0.0
        self._dub_peaks: np.ndarray = np.zeros(0, dtype=np.float32)
        self._dub_dur: float = 0.0
        self.gain = {"video": 1.0, "dub": 1.0}      # how much larger each lane is drawn
        self._hd: dict = {}            # full-resolution data per lane ("video" / "dub"), see hdwave

        self._offset_ms: float = 0.0
        self._tempo: float = 1.0
        self._playhead: float = 0.0

        self._zoom: float = 1.0
        self._view_start: float = 0.0   # seconds, left edge of visible window

        self._drag_start_x: float | None = None
        self._drag_start_offset: float = 0.0
        self._hover_x: float | None = None   # crosshair position (px), None when not hovered
        self._parts: list[Part] = []         # of a dub with cuts: blocks in its lane
        self._parts_end = 0.0                # s of the cut dub
        self._selected = self._lit = -1      # the chosen part, and the one under the mouse in the cut list
        self._loading: set[str] = set()      # lanes ("video" / "dub") whose waveform is being read
        self._dots = 0
        self._dots_timer = QTimer(self)      # moves the dots of "Loading waveform..."
        self._dots_timer.setInterval(400)
        self._dots_timer.timeout.connect(self._next_dot)
        self._span = (0, 0)                  # the pixels of the width that are being drawn
        self._colors = WaveColors()
        # a waveform that was loading fades in
        self._shown = {lane: Transition(self, self.update, ms=260, value=1.0) for lane in ("video", "dub")}

    def set_colors(self, colors: WaveColors) -> None:
        self._colors = colors
        self.update()

    # -- data setters --------------------------------------------------------
    def set_parts(self, parts: list[Part]) -> None:
        """The parts of the dub (their end must be known); one alone is drawn as a dub without cuts."""
        self._parts = parts if len(parts) > 1 else []
        self._parts_end = max((p.stop for p in self._parts), default=0.0)
        self._clamp_view()
        self.update()

    def set_selected_part(self, index: int) -> None:
        self._selected = index
        self.update()

    def light_part(self, index: int) -> None:
        """Show which part a row of the cut list is about (-1: none)."""
        self._lit = index
        self.update()

    def part_at(self, sec: float) -> int | None:
        """The part at a time of the video: the one heard there, else a silent one."""
        at = (sec - self._offset_ms / 1000.0) * self._tempo
        there = [p for p in self._parts if p.start + p.hidden <= at < p.stop]
        return min(there, key=lambda p: p.muted).index if there else None

    def start_loading(self, lane: str) -> None:
        """Empty "video" or "dub" and show that its waveform is loading, until it is set or cleared."""
        if lane == "video":
            self.clear_video_waveform()
        else:
            self.clear_dub_waveform()
        self._loading.add(lane)
        self._shown[lane].go(0, animate=False)
        self._dots_timer.start()

    def _stop_loading(self, lane: str) -> None:
        self._loading.discard(lane)
        self._shown[lane].go(1)
        if not self._loading:
            self._dots_timer.stop()

    def _next_dot(self) -> None:
        self._dots = (self._dots + 1) % 4
        self.update()

    def set_video_waveform(self, peaks: np.ndarray, duration: float) -> None:
        self._stop_loading("video")
        self._video_peaks, self._video_dur = peaks, max(duration, 0.0)
        self._clamp_view()
        self.update()

    def set_dub_waveform(self, peaks: np.ndarray, duration: float) -> None:
        self._stop_loading("dub")
        self._dub_peaks, self._dub_dur = peaks, max(duration, 0.0)
        self._clamp_view()
        self.update()

    def clear_video_waveform(self) -> None:
        self._stop_loading("video")
        self._video_peaks = np.zeros(0, dtype=np.float32)
        self._video_dur = 0.0
        self._hd.pop("video", None)
        self.update()

    def clear_dub_waveform(self) -> None:
        self._stop_loading("dub")
        self._dub_peaks = np.zeros(0, dtype=np.float32)
        self._dub_dur = 0.0
        self._hd.pop("dub", None)
        self.update()

    def set_detail(self, lane: str, hd) -> None:
        """Full-resolution data (``hdwave.HD``) for "video" or "dub": sharp drawing at every zoom."""
        self._hd[lane] = hd
        self.update()

    def set_gain(self, lane: str, db: int) -> None:
        self.gain[lane] = 10 ** (db / 20)
        self.update()

    def set_offset(self, offset_ms: float) -> None:
        self._offset_ms = offset_ms
        self.update()

    def set_tempo(self, tempo: float) -> None:
        self._tempo = max(tempo, 1e-6)
        self._clamp_view()
        self.update()

    def set_playhead(self, seconds: float) -> None:
        """Draw again only where the line was and where it is now: this comes many times a second."""
        before, self._playhead = self._visible_x(self._playhead), seconds
        after = self._visible_x(seconds)
        if after != before:
            for x in {before, after} - {None}:
                self.update(x - 1, 0, 3, self.height())

    # -- zoom / pan ----------------------------------------------------------
    def zoom(self) -> float:
        return self._zoom

    def view_start(self) -> float:
        return self._view_start

    def timeline(self) -> float:
        dub_on_video = (self._parts_end or self._dub_dur) / self._tempo if self._dub_dur else 0.0
        return max(self._video_dur, dub_on_video, 0.001)

    def visible_len(self) -> float:
        return self.timeline() / self._zoom

    def set_zoom(self, zoom: float, center_sec: float | None = None,
                 center_frac: float = 0.5) -> None:
        zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, zoom))
        if center_sec is None:
            center_sec = self._view_start + self.visible_len() * center_frac
        self._zoom = zoom
        new_len = self.visible_len()
        self._view_start = center_sec - new_len * center_frac
        self._clamp_view()
        self.viewChanged.emit()
        self.update()

    def set_view_start(self, start: float) -> None:
        self._view_start = start
        self._clamp_view()
        self.viewChanged.emit()
        self.update()

    def reset_zoom(self) -> None:
        self.set_zoom(1.0)

    def _clamp_view(self) -> None:
        max_start = max(0.0, self.timeline() - self.visible_len())
        self._view_start = min(max(self._view_start, 0.0), max_start)

    # -- coordinate mapping (view-aware) -------------------------------------
    def _sec_to_x(self, sec: float) -> float:
        return (sec - self._view_start) / self.visible_len() * self.width()

    def _visible_x(self, sec: float) -> int | None:
        """The pixel of ``sec``, or None outside the view. Without a waveform the timeline is ~0 s long, so a
        time far into the video would be a pixel too big for Qt: drawing it fails and stops the painting."""
        x = self._sec_to_x(sec)
        return int(x) if 0 <= x <= self.width() else None

    def _x_to_sec(self, x: float) -> float:
        return self._view_start + (x / self.width()) * self.visible_len() if self.width() else 0.0

    def _dx_to_sec(self, dx: float) -> float:
        return (dx / self.width()) * self.visible_len() if self.width() else 0.0

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        c = self._colors
        p.fillRect(self.rect(), c.bg)
        w, h = self.width(), self.height()
        lane_h = h / 2
        video_mid, dub_mid = lane_h / 2, lane_h + lane_h / 2
        area = event.rect()
        self._span = max(0, area.left()), min(w, area.right() + 1)

        self._paint_grid(p, w, h, lane_h)

        p.setOpacity(self._shown["video"].value)
        self._paint_lane(p, self._video_peaks, self._video_dur, w, video_mid,
                         lane_h, c.video, offset_s=0.0, tempo=1.0)
        p.setOpacity(self._shown["dub"].value)
        if self._parts and self._dub_dur:
            self._paint_parts(p, w, dub_mid, lane_h)
        else:
            self._paint_lane(p, self._dub_peaks, self._dub_dur, w, dub_mid,
                             lane_h, c.dub, offset_s=self._offset_ms / 1000.0,
                             tempo=self._tempo)
        p.setOpacity(1.0)

        for lane, mid, color in (("video", video_mid, c.video), ("dub", dub_mid, c.dub)):
            if lane in self._loading:
                text = ui_text("Loading waveform")
                fm = p.fontMetrics()
                p.setPen(color)                  # the width of all the dots, so the text doesn't move
                p.drawText((w - fm.horizontalAdvance(text + "...")) // 2, int(mid) + fm.ascent() // 2,
                           text + "." * self._dots)

        # labels
        has_audio = self._video_dur or "video" in self._loading
        self._label(p, 8, 16, ui_text("VIDEO (reference)") if has_audio else ui_text("VIDEO (no audio)"), c.video)
        dub_label = ui_text("DUB")
        if abs(self._tempo - 1.0) > 1e-6:
            # End drift: how far fps/stretch moves the dub's tail vs un-conformed.
            drift = self._dub_dur * (1.0 / self._tempo - 1.0) if self._dub_dur else 0.0
            dub_label = (f"{ui_text('DUB')}   ({ui_text('tempo')} {self._tempo:.4f}×   "
                         f"{ui_text('end drift')} {drift:+.2f}s)")

        # offset marker
        ox = self._visible_x(self._offset_ms / 1000.0)
        p.setPen(QPen(c.offset, 2))
        if ox is not None:
            p.drawLine(ox, int(lane_h) + 21, ox, h)      # below the lane's name
        label_x = ox + 4 if ox is not None else 0 if self._offset_ms / 1000.0 < self._view_start else w
        self._label(p, 8, int(lane_h) + 16, dub_label, c.dub)
        text = f"{self._offset_ms:+.0f} ms"
        self._label(p, max(8, min(label_x, w - 8 - p.fontMetrics().horizontalAdvance(text))), int(lane_h) + 34,
                    text, c.offset)

        # playhead
        px = self._visible_x(self._playhead)
        if self._playhead > 0 and px is not None:
            p.setPen(QPen(c.playhead, 1))
            p.drawLine(px, 0, px, h)

        # hover crosshair — full-height dashed line + time label
        if self._hover_x is not None:
            cx = int(self._hover_x)
            pen = QPen(c.hover, 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(cx, 0, cx, h)
            t = self._x_to_sec(self._hover_x)
            step = _nice_step(self.visible_len() / 10.0)
            label = _fmt_time(t, step)
            self._label(p, cx + 6 if cx + 60 < w else cx - 52, 16, label, c.hover)
        if c.around is not None:
            self._round_corners(p)
        p.end()

    def _label(self, p: QPainter, x: int, y: int, text: str, color: QColor) -> None:
        """Text on a patch of background, so that it can be read over the waveform."""
        patch = p.fontMetrics().boundingRect(text).translated(x, y).adjusted(-3, -1, 3, 1)
        p.fillRect(patch, self._colors.bg)
        p.setPen(color)
        p.drawText(x, y, text)

    def _round_corners(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        frame, corners = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), QPainterPath()
        corners.addRect(QRectF(self.rect()))
        corners.addRoundedRect(frame, _CORNER, _CORNER)      # odd-even: only what is outside the frame
        p.fillPath(corners, self._colors.around)
        p.setPen(QPen(self._colors.grid, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(frame, _CORNER, _CORNER)

    def _paint_grid(self, p: QPainter, w: int, h: int, lane_h: float) -> None:
        p.setPen(QPen(self._colors.grid, 1))
        p.drawLine(0, int(lane_h), w, int(lane_h))   # lane divider
        vis = self.visible_len()
        if vis <= 0:
            return
        step = _nice_step(vis / 10.0)
        first = (int(self._view_start / step) + 1) * step
        t = first
        p.setPen(QPen(self._colors.grid, 1))
        while t < self._view_start + vis:
            gx = int(self._sec_to_x(t))
            p.drawLine(gx, 0, gx, h)
            p.setPen(self._colors.tick)
            p.drawText(gx + 2, h - 4, _fmt_time(t, step))
            p.setPen(QPen(self._colors.grid, 1))
            t += step

    def _paint_lane(self, p: QPainter, peaks: np.ndarray, dur: float, w: int,
                    mid: float, lane_h: float, color: QColor, *,
                    offset_s: float, tempo: float, span: tuple[int, int] | None = None) -> None:
        # real per-pixel maximum, antialiased (no aliasing when zoomed out, no steps when zoomed in)
        hdwave.paint_lane(self, p, peaks, dur, w, mid, lane_h, color, offset_s=offset_s, tempo=tempo,
                           span=span or self._span)

    def _part_x(self, dub_s: float) -> float:
        """The pixel of a time of the cut dub, never far outside the view (Qt can't draw there)."""
        x = self._sec_to_x(self._offset_ms / 1000.0 + dub_s / self._tempo)
        return max(-20.0, min(x, self.width() + 20.0))

    def _paint_parts(self, p: QPainter, w: int, mid: float, lane_h: float) -> None:
        """Every part of the dub as a block with its own waveform. A silent one is only an outline; where a part
        covers the beginning of the next, stripes show both and how long that is."""
        c, top, height = self._colors, lane_h + 2, lane_h - 4
        lane_opacity = p.opacity()

        def wave(part: Part, first: float, last: float, color: QColor, opacity: float) -> None:
            p.save()
            p.setClipRect(QRectF(first, top, last - first, height))
            p.setOpacity(lane_opacity * opacity)
            self._paint_lane(p, self._dub_peaks, self._dub_dur, w, mid, lane_h, color, tempo=self._tempo,
                             offset_s=self._offset_ms / 1000.0 + (part.start - part.src) / self._tempo,
                             span=(max(self._span[0], int(first)), min(self._span[1], int(last) + 1)))
            p.restore()

        def tint(color: QColor, alpha: int) -> QColor:
            return QColor(color.red(), color.green(), color.blue(), alpha)

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for part in sorted(self._parts, key=lambda part: not part.muted):       # silent ones at the back
            x0, x1 = self._part_x(part.start), self._part_x(part.stop)
            heard = self._part_x(part.start + part.hidden)
            if x1 <= 0 or x0 >= w or heard >= x1:
                continue
            chosen, lit = part.index == self._selected, part.index == self._lit
            block = QRectF(heard, top, max(2.0, x1 - heard), height).adjusted(1, 1, -1, -1)
            p.setBrush(Qt.BrushStyle.NoBrush if part.muted else tint(c.dub, 70 if chosen or lit else 28))
            p.setPen(QPen(c.playhead if chosen else c.dub, 2 if chosen or lit else 1,
                          Qt.PenStyle.DashLine if part.muted else Qt.PenStyle.SolidLine))
            p.drawRoundedRect(block, 5, 5)
            wave(part, heard, x1, c.dub, 0.2 if part.muted else 1.0)
            if block.width() > 26:
                self._label(p, int(max(block.left(), 0)) + 7, int(block.bottom()) - 16, str(part.index + 1),
                            c.tick if part.muted else c.dub)
        for part in self._parts:
            x0, x1 = self._part_x(part.start), self._part_x(part.start + part.hidden)
            if part.hidden / self._tempo < 0.002 or x1 <= 0 or x0 >= w:
                continue
            both = QRectF(x0, top, max(3.0, x1 - x0), height).adjusted(0, 1, 0, -1)
            wave(part, x0, x1, c.overlap, 0.6)
            p.fillRect(both, tint(c.overlap, 45))
            p.fillRect(both, QBrush(tint(c.overlap, 170), Qt.BrushStyle.BDiagPattern))
            p.setPen(QPen(c.overlap, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(both)
            text = f"⚠ {part.hidden / self._tempo:.2f} s"
            wide = p.fontMetrics().horizontalAdvance(text) + 10
            if both.width() > 10:
                x = min(max(both.center().x() - wide / 2 + 5, 5), w - wide)
                self._label(p, int(x), int(mid) + 5, text, c.overlap)
        p.restore()

    # -- interaction ---------------------------------------------------------
    def wheelEvent(self, e: QWheelEvent) -> None:  # noqa: N802
        dy = e.angleDelta().y()
        if dy == 0:
            return
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.set_view_start(self._view_start - (dy / 120) * self.visible_len() * 0.15)
        else:
            cursor_x = e.position().x()
            cursor_sec = self._x_to_sec(cursor_x)
            factor = _ZOOM_STEP if dy > 0 else 1.0 / _ZOOM_STEP
            self.set_zoom(self._zoom * factor, center_sec=cursor_sec,
                          center_frac=cursor_x / self.width() if self.width() else 0.5)
        e.accept()

    def mouseDoubleClickEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        self.reset_zoom()

    def mousePressEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_start_x = e.position().x()
            self._drag_start_offset = self._offset_ms

    def mouseMoveEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        self._hover_x = e.position().x()
        if self._drag_start_x is not None:
            delta_ms = self._dx_to_sec(e.position().x() - self._drag_start_x) * 1000.0
            self._offset_ms = self._drag_start_offset + delta_ms
            self.offsetChanged.emit(self._offset_ms)
        self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover_x = None
        self.update()

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        self._drag_start_x = None


class _GainBox(QSpinBox):
    def __init__(self) -> None:
        super().__init__()
        self.setRange(-20, 30)
        self.setSuffix(" dB")
        self.setMinimumWidth(66)            # narrower only when the window is: it must still fit in half a screen
        self.setMaximumWidth(92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(ui_text("Louder / quieter, only here: the export doesn't change"))

    def textFromValue(self, value: int) -> str:  # noqa: N802
        return f"{value:+d}" if value else "0"


class WaveformWidget(QWidget):
    """Canvas + scrollbar + zoom controls + per-lane mute toggles."""

    offsetChanged   = Signal(float)
    videoMuted      = Signal(bool)   # True = muted
    dubMuted        = Signal(bool)
    gainChanged     = Signal(str, int)      # "video" / "dub", dB

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._syncing = False
        self.canvas = WaveformCanvas()

        self.scroll = QScrollBar(Qt.Orientation.Horizontal)
        self.scroll.setRange(0, 0)

        # -- mute buttons (one per lane) ------------------------------------
        self._mute_icons = None                         # (sound on, muted); None: emoji in the text
        self._btn_video_mute = QPushButton()
        self._btn_video_mute.setCheckable(True)
        self._btn_video_mute.setChecked(True)           # video muted by default
        self._btn_video_mute.setToolTip(ui_text("Toggle video audio on/off"))
        self._btn_dub_mute = QPushButton()
        self._btn_dub_mute.setCheckable(True)
        self._btn_dub_mute.setChecked(False)            # dub audible by default
        self._btn_dub_mute.setToolTip(ui_text("Toggle dub audio on/off"))
        self._show_mutes()
        self._btn_video_mute.toggled.connect(self._on_video_mute)
        self._btn_dub_mute.toggled.connect(self._on_dub_mute)

        # -- zoom controls --------------------------------------------------
        self._zoom_label = QLabel("1.0×")
        self._zoom_label.setMinimumWidth(48)
        zoom_out = QPushButton("−")
        zoom_in  = QPushButton("+")
        zoom_reset = QPushButton(ui_text("Reset"))
        for b in (zoom_out, zoom_in):
            b.setFixedWidth(30)
            b.setObjectName("Nudge")
        zoom_out.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom() / _ZOOM_STEP))
        zoom_in.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom() * _ZOOM_STEP))
        zoom_reset.clicked.connect(self.canvas.reset_zoom)

        self.gains = {}
        bar = QHBoxLayout()
        for lane, button in (("video", self._btn_video_mute), ("dub", self._btn_dub_mute)):
            gain = self.gains[lane] = _GainBox()
            gain.valueChanged.connect(lambda db, lane=lane: self._on_gain(lane, db))
            bar.addWidget(button)
            bar.addWidget(gain)
        bar.addSpacing(8)
        bar.addWidget(QLabel(ui_text("Zoom:")))
        bar.addWidget(zoom_out)
        bar.addWidget(zoom_in)
        bar.addWidget(self._zoom_label)
        bar.addWidget(zoom_reset)
        bar.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.canvas, 1)
        root.addWidget(self.scroll)
        root.addLayout(bar)

        self.canvas.offsetChanged.connect(self.offsetChanged)
        self.canvas.viewChanged.connect(self._sync_scrollbar)
        self.scroll.valueChanged.connect(self._on_scroll)

    # -- mute helpers --------------------------------------------------------
    def _show_mutes(self) -> None:
        for btn, name in ((self._btn_video_mute, "Video"), (self._btn_dub_mute, "Dub")):
            muted = btn.isChecked()
            if self._mute_icons:
                btn.setIcon(self._mute_icons[muted])
            btn.setText(("" if self._mute_icons else "🔇 " if muted else "🔊 ") + ui_text(name))
            btn.setStyleSheet("color: #888;" if muted else "")

    def set_look(self, colors: WaveColors, sound_on, muted) -> None:
        """The window's colours, and its icons for the two sound buttons."""
        self.canvas.set_colors(colors)
        self._mute_icons = (sound_on, muted)
        self._show_mutes()

    def _on_video_mute(self, muted: bool) -> None:
        self._show_mutes()
        self.videoMuted.emit(muted)

    def _on_dub_mute(self, muted: bool) -> None:
        self._show_mutes()
        self.dubMuted.emit(muted)

    def _on_gain(self, lane: str, db: int) -> None:
        self.canvas.set_gain(lane, db)
        self.gainChanged.emit(lane, db)

    # -- forwarded API -------------------------------------------------------
    def set_video_waveform(self, peaks: np.ndarray, duration: float) -> None:
        self.canvas.set_video_waveform(peaks, duration)
        self._sync_scrollbar()

    def set_dub_waveform(self, peaks: np.ndarray, duration: float) -> None:
        self.canvas.set_dub_waveform(peaks, duration)
        self._sync_scrollbar()

    set_waveform = set_dub_waveform  # backwards-compatible alias

    def start_loading(self, lane: str) -> None:
        self.canvas.start_loading(lane)
        self._sync_scrollbar()

    def clear_video_waveform(self) -> None:
        self.canvas.clear_video_waveform()

    def clear_dub_waveform(self) -> None:
        self.canvas.clear_dub_waveform()
        self._sync_scrollbar()

    def set_detail(self, lane: str, hd) -> None:
        self.canvas.set_detail(lane, hd)

    def set_offset(self, offset_ms: float) -> None:
        self.canvas.set_offset(offset_ms)

    def set_tempo(self, tempo: float) -> None:
        self.canvas.set_tempo(tempo)
        self._sync_scrollbar()

    def set_playhead(self, seconds: float) -> None:
        self.canvas.set_playhead(seconds)

    # -- scrollbar <-> canvas sync ------------------------------------------
    def _sync_scrollbar(self) -> None:
        self._zoom_label.setText(f"{self.canvas.zoom():.1f}×")
        total = self.canvas.timeline()
        zoom = self.canvas.zoom()
        if zoom <= _MIN_ZOOM + 1e-6 or total <= 0:
            self._syncing = True
            self.scroll.setRange(0, 0)
            self.scroll.setEnabled(False)
            self._syncing = False
            return
        page = int(_SCROLL_RES / zoom)
        self._syncing = True
        self.scroll.setEnabled(True)
        self.scroll.setPageStep(page)
        self.scroll.setSingleStep(max(1, page // 10))
        self.scroll.setRange(0, _SCROLL_RES - page)
        self.scroll.setValue(int(self.canvas.view_start() / total * _SCROLL_RES))
        self._syncing = False

    def _on_scroll(self, value: int) -> None:
        if self._syncing:
            return
        total = self.canvas.timeline()
        self.canvas.set_view_start(value / _SCROLL_RES * total)


# -- helpers ---------------------------------------------------------------
def _nice_step(raw: float) -> float:
    """Round a raw seconds-per-division up to a human-friendly value."""
    if raw <= 0:
        return 1.0
    import math
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _fmt_time(sec: float, step: float) -> str:
    if step < 1:
        return f"{sec:.2f}s"
    if sec < 60:
        return f"{sec:.0f}s"
    return f"{int(sec // 60)}:{int(sec % 60):02d}"
