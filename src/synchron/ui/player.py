"""The preview player as the window shows it: round play button, times and a time bar that grows."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QLabel, QStyle, QStyleOptionSlider

from synchron.gui.anim import Transition
from synchron.gui.player_widget import PreviewPlayer, SeekSlider
from synchron.i18n import tr

from . import icons
from .dub_picture import PictureView
from .style import color
from .widgets import Button, painter, set_label_icon


def fmt_pos(sec: float) -> str:
    m, s = divmod(round(max(0.0, sec or 0.0), 1), 60)         # rounded first: 5:00.0, not 4:60.0
    h, m = divmod(int(m), 60)
    return f"{h}:{m:02d}:{s:04.1f}" if h else f"{m}:{s:04.1f}"


def fmt_dur(sec: float) -> str:
    sec = max(0, int(round(sec or 0)))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class TimeBar(SeekSlider):
    """A thin line that gets thicker, with a handle, under the mouse or with the keyboard focus."""

    def __init__(self, *args):
        super().__init__(*args)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(26)
        self._grow = Transition(self, self.update)

    def _refresh(self) -> None:
        self._grow.go(self.underMouse() or self.hasFocus() or self.isSliderDown())

    def enterEvent(self, e) -> None:  # noqa: N802
        self._grow.go(1)
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        super().leaveEvent(e)
        self._grow.go(self.hasFocus() or self.isSliderDown())

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(e)
        self._refresh()

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self._refresh()

    def paintEvent(self, e) -> None:  # noqa: N802
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt,
                                             QStyle.SubControl.SC_SliderHandle, self)
        t, x, mid = self._grow.value, handle.center().x() + 0.5, self.height() / 2
        thick = 4 + 4 * t
        bar = QRectF(0, mid - thick / 2, self.width(), thick)
        p = painter(self)
        p.setBrush(color("edge"))
        p.drawRoundedRect(bar, thick / 2, thick / 2)
        p.setBrush(color("accent"))
        if self.value() > self.minimum():
            p.drawRoundedRect(QRectF(0, bar.y(), x, thick), thick / 2, thick / 2)
        r = 7.5 * t
        p.drawEllipse(QRectF(x - r, mid - r, 2 * r, 2 * r))
        p.end()


class Player(PreviewPlayer):
    slider_class = TimeBar

    def _build_ui(self) -> None:
        super()._build_ui()
        root, bar = self.layout(), self.controls
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        self.view = PictureView()                # instead of the video widget: with the dub's picture, or for HDR
        self.view.setVisible(False)
        self.view.video_sink.videoFrameChanged.connect(self._on_picture)
        root.insertWidget(1, self.view, 1)
        bar.setSpacing(12)
        self._playing = False
        play = Button()
        play.setObjectName("Play")
        play.radius = 21
        play.setFixedSize(42, 42)
        play.setIconSize(QSize(20, 20))
        play.clicked.connect(self.toggle)
        bar.replaceWidget(self._play_btn, play)
        self._play_btn.deleteLater()
        self._play_btn = play
        self._now, self._total = QLabel(fmt_dur(0)), QLabel(fmt_dur(0))
        self._total.setObjectName("Time")
        self._now.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for lab in (self._now, self._total):
            lab.setMinimumWidth(lab.fontMetrics().horizontalAdvance("0:00:00") + 4)   # so the bar doesn't move
        self._vol_icon = QLabel()
        bar.insertWidget(1, self._now)
        bar.insertWidget(3, self._total)
        bar.insertWidget(4, self._vol_icon)
        self._vol.setFixedWidth(90)
        self._vol.valueChanged.connect(lambda _: self._refresh_volume())
        self._video.durationChanged.connect(lambda ms: self._total.setText(fmt_dur(ms / 1000)))
        self.positionChanged.connect(lambda sec: self._now.setText(fmt_dur(int(sec))))
        self.refresh()

    def draw_in_view(self, on: bool) -> None:
        """Draw the video in ``view``, which can show the dub's picture too and corrects HDR, or in the usual widget."""
        if on == self.view.isVisibleTo(self):
            return
        self.view.setVisible(on)
        self._video_widget.setVisible(not on)
        if on:
            self._video.setVideoSink(self.view.video_sink)
        else:
            self._video.setVideoOutput(self._video_widget)
        if self._video.playbackState() == QMediaPlayer.PlaybackState.PausedState:
            self._video.setPosition(self._video.position())      # the new place has no picture yet

    def show_still(self, ms: int) -> None:
        """Pause at ``ms`` and show that picture, also when nothing was played yet."""
        self.pause()
        self.seek_ms(ms)

    def _show_playing(self, playing: bool) -> None:
        self._playing = playing
        self._play_btn.setIcon(icons.icon("pause" if playing else "play", QColor("white"), 20))
        text = tr("pl.pause" if playing else "pl.play")
        self._play_btn.setToolTip(text)
        self._play_btn.setAccessibleName(text)

    def _refresh_volume(self) -> None:
        set_label_icon(self._vol_icon, "volume" if self._vol.value() else "muted", "muted")

    def refresh(self) -> None:
        """Draw the icons and texts again, after a change of theme or language."""
        self._show_playing(self._playing)
        self._refresh_volume()
        self._vol.setToolTip(tr("pl.volume.tip"))
        self._vol.setAccessibleName(tr("pl.volume"))
        self._seek_slider.setAccessibleName(tr("pl.time"))
