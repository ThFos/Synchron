"""The dub's own picture next to or over the video's, to check by eye that the two show the same scene."""
from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRectF, QSize, QSizeF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from synchron.core.ffmpeg_utils import run_streaming
from synchron.core.hdr import HDR_FILTER
from synchron.gui.player_widget import ResetSlider
from synchron.i18n import IS_MAC, tr

from .cuts import src_at_video
from .video_frame import frame_image
from .widgets import Switch

log = logging.getLogger(__name__)

_FPS = 30
_AHEAD = 20                 # pictures kept ready
_BACK_S = 0.3               # while playing: a picture this much too late is left alone
_BACK_PAUSED_S = 0.02
_READ_ON_S = 5.0            # up to here reading on is as fast as a jump
_PREPARE_S = 1.5            # how early the place after a cut is read
_JUMP_WAIT_MS = 150
_KEY_PICTURES_S = 6.0       # recordings have one every 0.5-4 s
_INDEXED = (".mkv", ".mp4", ".m4v", ".mov", ".webm")    # ffmpeg jumps to the key picture before the place
_INDEXED_S = 0.5            # enough there: an mp4 counts a little differently
_MARGIN = 10
USUAL_OPACITY = 40          # percent


# ---------------------------------------------------------------- which picture belongs where
@dataclass(frozen=True, slots=True)
class DubPlace:
    second: float           # in the dub's file, as a player counts
    rate: float             # how fast it plays there


@dataclass(frozen=True, slots=True)
class Hold:
    """Follow the dub straight on from one point, past the cuts: at a difference that shows the scene which
    only one of the two has, next to what the other shows instead."""
    video_s: float
    dub_s: float
    tempo: float
    length: float           # seconds of video it lasts

    def covers(self, video_s: float) -> bool:
        return self.video_s - 1.0 <= video_s <= self.video_s + self.length


def dub_place(video_s: float, offset_ms: float, tempo: float, cuts: list[dict], delay_s: float,
              hold: Hold | None = None) -> DubPlace | None:
    """Where the dub's picture is at ``video_s``; None before the dub starts. ``delay_s``: how much later
    than its file the dub's sound starts (the settings count from the sound)."""
    if hold is not None and hold.covers(video_s):
        second, rate = hold.dub_s + (video_s - hold.video_s) * hold.tempo, hold.tempo
    elif video_s < offset_ms / 1000.0:
        return None
    else:
        second, rate = src_at_video(cuts, video_s, offset_ms, tempo), tempo
    second += delay_s
    return DubPlace(second, rate) if second >= 0 else None


# ---------------------------------------------------------------- drawing
def fitted(size: QSizeF, area: QRectF) -> QRectF:
    """``size`` as large as fits in the middle of ``area``."""
    if size.isEmpty() or area.isEmpty():
        return QRectF()
    s = size.scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
    return QRectF(area.center().x() - s.width() / 2, area.center().y() - s.height() / 2, s.width(), s.height())


def corner(size: QSizeF, area: QRectF) -> QRectF:
    """``size`` in the top right corner of ``area``, about a third of its width."""
    if size.isEmpty() or area.isEmpty():
        return QRectF()
    box = QSizeF(max(120.0, area.width() * 0.3), area.height() * 0.45)
    s = size.scaled(box, Qt.AspectRatioMode.KeepAspectRatio)
    return QRectF(area.right() - _MARGIN - s.width(), area.top() + _MARGIN, s.width(), s.height())


class PictureView(QWidget):
    """Draws the video and the dub's picture. (A QVideoWidget is a window of its own: nothing see-through
    can be put over it.) A click on the small picture lays it over the video, another one puts it back."""
    overChanged = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.ffmpeg = ""                        # for the colours of an HDR video
        self.over = False
        self.opacity = 0.4
        self.video_sink = QVideoSink(self)
        self._frame = QVideoFrame()             # turned into a picture only when it is drawn
        self._video: QImage | None = None
        self._dub: QImage | None = None
        self.waiting = False                    # the dub's picture is still the one of an earlier place
        self.video_sink.videoFrameChanged.connect(self._on_video)

    def _on_video(self, frame: QVideoFrame) -> None:
        self._frame, self._video = frame, None
        self.update()

    def set_dub(self, image: QImage | None) -> None:
        if image is None and self._dub is None:
            return
        self._dub, self.waiting = image, False
        self.update()

    def set_waiting(self) -> None:
        self.waiting = True
        self.update()

    def set_opacity(self, value: float) -> None:
        self.opacity = value
        self.update()

    def set_over(self, over: bool) -> None:
        if over != self.over:
            self.over = over
            self.overChanged.emit(over)
            self.update()

    def dub_rect(self) -> QRectF:
        if self._dub is None:
            return QRectF()
        area, size = QRectF(self.rect()), QSizeF(self._dub.size())
        return fitted(size, area) if self.over else corner(size, area)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(640, 360)

    def resizeEvent(self, e) -> None:  # noqa: N802
        if self._frame.isValid():
            self._video = None                  # it was made for the old size
        super().resizeEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.dub_rect().contains(e.position())
                       else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.dub_rect().contains(e.position()):
            self.set_over(not self.over)
        else:
            super().mousePressEvent(e)

    def paintEvent(self, e) -> None:  # noqa: N802
        if self._video is None and self._frame.isValid():
            self._video = frame_image(self._frame, round(self.width() * self.devicePixelRatio()), self.ffmpeg)
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.black)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self._video is not None and not self._video.isNull():
            p.drawImage(fitted(QSizeF(self._video.size()), QRectF(self.rect())), self._video)
        if self._dub is not None:
            r = self.dub_rect()
            p.setOpacity(self.opacity if self.over else 1.0)
            p.drawImage(r, self._dub)
            if self.waiting:
                p.fillRect(r, QColor(0, 0, 0, 170))
                p.setPen(Qt.GlobalColor.white)
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, "…")
            if not self.over:
                p.setPen(QPen(QColor(255, 255, 255, 190), 1.5))
                p.drawRect(r)
        p.end()


# ---------------------------------------------------------------- keeping it in step
class DubStream(QThread):
    """The dub's pictures from ``start`` on, read a little ahead. (Not a second QMediaPlayer: in a .ts it jumps
    to the next key picture, up to seconds away, and stands still until the time gets there.)

    ffmpeg's own jump has the same fault there, so it jumps to well before the place and chooses by picture time.
    """
    arrived = Signal()                          # there is a picture again after there was none

    def __init__(self, ffmpeg: str, path: str, start: float, hdr: bool = False) -> None:
        super().__init__()
        self._hdr = hdr
        self._ffmpeg, self._path, self.begin = ffmpeg, path, start
        self._lead = _INDEXED_S if path.lower().endswith(_INDEXED) else _KEY_PICTURES_S
        self._at = self._newest = start         # seconds of the picture taken last / read last
        self._count = 0
        self._pictures: deque[tuple[float, QImage]] = deque()
        self._room = threading.Condition()
        self._stopped = False
        self._data = bytearray()

    def covers(self, second: float, back: float = _BACK_S) -> bool:
        """True if ``second`` is at most ``back`` before the picture taken last, or comes soon by reading on."""
        return self._at - back <= second <= self._newest + _READ_ON_S

    def take(self, second: float) -> QImage | None:
        """The picture for ``second``, None if it is the one taken last or not read yet."""
        image = None
        with self._room:
            while self._pictures and self._pictures[0][0] <= second + 0.5 / _FPS:
                self._at, image = self._pictures.popleft()
            self._room.notify()
        return image

    def stop(self) -> None:
        with self._room:
            self._stopped = True
            self._pictures.clear()
            self._room.notify()

    def run(self) -> None:
        first = max(0.0, self.begin)
        pick = (f"select='gte(t,{first - 0.1:.3f})',fps={_FPS}:start_time={first:.3f},"
                f"scale='min(960,iw*sar)':-2,setsar=1,{HDR_FILTER if self._hdr else ''}"
                "format=rgb24")         # 10-bit video: else 16-bit pictures
        try:
            run_streaming([self._ffmpeg, "-hide_banner", "-v", "error", "-noaccurate_seek",
                           *(["-hwaccel", "auto"] if IS_MAC else []),      # on Windows it slows the video down
                           "-ss", f"{max(0.0, first - self._lead):.3f}", "-copyts", "-start_at_zero",
                           "-i", self._path, "-map", "0:V:0", "-vf", pick, "-fps_mode", "passthrough",
                           "-f", "image2pipe", "-c:v", "ppm", "-"], self._on_data, lambda: self._stopped)
        except Exception as exc:  # noqa: BLE001
            if not self._stopped:
                log.warning("No picture of the dub from %.2f s: %s", self.begin, exc)

    def _on_data(self, chunk: bytes) -> None:
        self._data += chunk
        while (head := self._data[:32].split(b"\n", 3)) and len(head) == 4:     # P6, "width height", 255
            w, h = map(int, head[1].split())
            start = sum(map(len, head[:3])) + 3
            end = start + w * h * 3
            if len(self._data) < end:
                return
            pixels = bytes(self._data[start:end])
            del self._data[:end]
            # the format that is drawn fastest; also a copy, which outlives ``pixels``
            self._put(QImage(pixels, w, h, w * 3, QImage.Format.Format_RGB888).convertToFormat(
                QImage.Format.Format_RGB32))

    def _put(self, image: QImage) -> None:
        with self._room:
            self._room.wait_for(lambda: self._stopped or len(self._pictures) < _AHEAD)
            if self._stopped:
                return
            second = max(0.0, self.begin) + self._count / _FPS
            self._count += 1
            self._newest = second
            self._pictures.append((second, image))
            first = len(self._pictures) == 1
        if first:
            self.arrived.emit()


class DubPicture(QObject):
    """Shows, for each picture of the video, the dub's picture that belongs to it."""

    def __init__(self, video: QMediaPlayer, view: PictureView, place: Callable[[float], DubPlace | None],
                 start_worker: Callable[[QThread], None], ffmpeg: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._video, self._view, self._place = video, view, place
        self._start_worker, self._ffmpeg = start_worker, ffmpeg
        self._path = ""
        self._hdr = False
        self._second = -1.0                     # the dub second wanted last
        self._stream: DubStream | None = None
        self._next: DubStream | None = None     # for the place after a cut that comes soon
        self._jump_timer = QTimer(self)
        self._jump_timer.setSingleShot(True)
        self._jump_timer.setInterval(_JUMP_WAIT_MS)
        self._jump_timer.timeout.connect(self._jump)
        view.video_sink.videoFrameChanged.connect(lambda _: self.follow())
        video.positionChanged.connect(lambda _: self.follow())
        video.playbackStateChanged.connect(lambda _: self.follow())

    def show(self, path: str, hdr: bool = False) -> None:
        """Show the picture of ``path`` ("": none)."""
        if path == self._path:
            return
        self._path, self._hdr = path, hdr
        self._stop()
        self._view.set_dub(None)
        self.follow()

    def _playing(self) -> bool:
        return self._video.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def _stop(self) -> None:
        self._jump_timer.stop()
        for s in (self._stream, self._next):
            if s is not None:
                s.stop()
        self._stream = self._next = None

    def _open(self, second: float) -> DubStream:
        s = DubStream(self._ffmpeg, self._path, second, self._hdr)
        s.arrived.connect(self.follow)
        self._start_worker(s)
        return s

    def _video_second(self) -> float:
        """The time of the picture that is seen; the player's own position is up to 50 ms old."""
        position = self._video.position() / 1000.0
        if self._playing():
            seen = self._view.video_sink.videoFrame().startTime() / 1e6
            if abs(seen - position) < 0.3:
                return seen
        return position

    def follow(self) -> None:
        """Go to the place that belongs to the video's position (also after the settings changed)."""
        if not self._path or not self._ffmpeg:
            return
        video_s = self._video_second()
        place = self._place(video_s)
        self._second = place.second if place else -1.0
        if place is None:
            self._jump_timer.stop()
            self._view.set_dub(None)
        else:
            self._show(place.second)
        if self._playing():
            self._prepare(video_s, place)

    def _show(self, second: float) -> None:
        back = _BACK_S if self._playing() else _BACK_PAUSED_S
        if self._stream is None or not self._stream.covers(second, back):
            if self._next is not None and self._next.covers(second, back):
                if self._stream is not None:
                    self._stream.stop()
                self._stream, self._next = self._next, None
            elif self._playing():
                self._jump()
                return
            else:
                self._jump_timer.start()        # paused: wait for the last jump of a drag
                return
        self._jump_timer.stop()
        image = self._stream.take(second)
        if image is not None:
            self._view.set_dub(image)

    def _jump(self) -> None:
        if self._path and self._second >= 0:
            self._stop()
            self._view.set_waiting()
            self._stream = self._open(self._second)

    def _prepare(self, video_s: float, now: DubPlace | None) -> None:
        """Start reading the place after a cut before the video gets there."""
        ahead = self._place(video_s + _PREPARE_S)
        if ahead is None:
            return
        if now is not None and now.second - _BACK_S <= ahead.second <= now.second + _PREPARE_S * now.rate + 0.5:
            return                              # reached by reading on
        if self._next is None or not self._next.covers(ahead.second):
            if self._next is not None:
                self._next.stop()
            self._next = self._open(max(0.0, ahead.second - 0.1))


# ---------------------------------------------------------------- the option under the video
class DubPictureBar(QWidget):
    """The switch that shows the dub's picture, and how strongly it covers the video when laid over it."""
    toggled = Signal(bool)
    opacityChanged = Signal(int)                # percent

    def __init__(self, on: bool, percent: int) -> None:
        super().__init__()
        self.switch = Switch()
        self.switch.setChecked(on)
        self.label = QLabel()
        self.slider = ResetSlider(5, 100, USUAL_OPACITY)
        self.slider.setValue(percent)
        self.slider.setFixedWidth(110)
        self.value = QLabel()
        self.value.setMinimumWidth(self.value.fontMetrics().horizontalAdvance("100%") + 4)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.switch, 1)
        for w in (self.label, self.slider, self.value):
            row.addWidget(w)
        self.switch.toggled.connect(lambda _: self.refresh())
        self.switch.toggled.connect(self.toggled)
        self.slider.valueChanged.connect(lambda _: self.refresh())
        self.slider.valueChanged.connect(self.opacityChanged)
        self.refresh()

    def refresh(self) -> None:
        self.switch.setText(tr("dubpic.show"))
        self.switch.setToolTip(tr("dubpic.show.tip"))
        self.label.setText(tr("dubpic.opacity"))
        self.slider.setToolTip(tr("dubpic.opacity.tip"))
        self.slider.setAccessibleName(tr("dubpic.opacity"))
        self.value.setText(f"{self.slider.value()}%")
        for w in (self.label, self.slider, self.value):
            w.setEnabled(self.switch.isChecked())
