"""Preview player: muted video + external dub audio with live offset & drift correction."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QSlider, QStyle, QStyleOptionSlider,
                               QVBoxLayout, QWidget)

from synchron.i18n import ui_text

log = logging.getLogger(__name__)

_DRIFT_THRESHOLD_MS = 120  # ignore smaller differences (normal position-report jitter)
_DRIFT_PERSIST      = 3    # a drift must be seen this many checks in a row (~0.45 s) to be corrected
_SYNC_INTERVAL_MS   = 150  # how often to check drift while playing


class SeekSlider(QSlider):
    """Horizontal time bar: a click anywhere jumps there (QSlider only moves one page towards the click)."""

    def mousePressEvent(self, e) -> None:  # noqa: N802
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)

        def rect(part):
            return self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt, part, self)

        handle = rect(QStyle.SubControl.SC_SliderHandle)
        if e.button() == Qt.MouseButton.LeftButton and not handle.contains(e.position().toPoint()):
            groove = rect(QStyle.SubControl.SC_SliderGroove)
            x = round(e.position().x()) - groove.x() - handle.width() // 2      # the handle's centre goes there
            value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), x,
                                                   groove.width() - handle.width(), opt.upsideDown)
            self.setValue(value)
            self.sliderMoved.emit(value)
        super().mousePressEvent(e)      # the handle is now under the mouse: holding it drags as usual


class ResetSlider(QSlider):
    """Horizontal slider that a double click takes back to its usual value."""

    def __init__(self, low: int, high: int, usual: int) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._usual = usual
        self.setRange(low, high)
        self.setValue(usual)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        self.setValue(self._usual)


class PreviewPlayer(QWidget):
    """Plays video (muted) and the dub audio together, applying offset + tempo.

    The fixed ms offset and the combined tempo (FPS conversion × time-stretch)
    are both previewed: tempo is applied via the audio player's playback rate.
    QtMultimedia does NOT pitch-correct a rate change, so the preview pitch
    shifts slightly when tempo != 1 — export uses the pitch-preserving path.
    """

    positionChanged = Signal(float)  # seconds (video timeline)
    slider_class = SeekSlider

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._offset_ms: float = 0.0
        self._gain = {"video": 0, "dub": 0}      # dB
        self._tempo: float = 1.0         # audio playback-rate multiplier (FPS × stretch)
        self._seeking = False            # guard against re-entrant setPosition calls
        self._drift_hits = 0             # consecutive checks that saw a drift
        self._last_audio_pos = -1        # the dub's position at the last check (to see if it stopped)

        self._video = QMediaPlayer(self)
        self._video_out = QAudioOutput(self)
        self._video_out.setMuted(True)
        self._video.setAudioOutput(self._video_out)
        self._video_widget = QVideoWidget(self)
        self._video.setVideoOutput(self._video_widget)
        self._picture_ms = 0             # when the picture on the screen starts
        self._ended = False
        self._video_widget.videoSink().videoFrameChanged.connect(self._on_picture)

        self._audio = QMediaPlayer(self)
        self._audio_out = QAudioOutput(self)
        self._audio.setAudioOutput(self._audio_out)
        self._dub_track = 0
        self._video_track: int | None = None    # None: the one the player takes by itself
        # keep the voice's pitch when the preview plays faster / slower (Qt 6.10+, where available)
        self.pitch_compensation = False
        self._can_compensate = False
        self._keep_pitch = True          # False: the pitch changes with the speed, like the export
        if hasattr(self._audio, "setPitchCompensation"):
            avail = self._audio.pitchCompensationAvailability()
            if avail != QMediaPlayer.PitchCompensationAvailability.Unavailable:
                self._audio.setPitchCompensation(True)
                self.pitch_compensation = bool(self._audio.pitchCompensation())
                self._can_compensate = self.pitch_compensation

        self._build_ui()

        self._video.positionChanged.connect(self._on_video_position)
        self._video.durationChanged.connect(lambda d: self._seek_slider.setRange(0, d))
        self._video.mediaStatusChanged.connect(self._on_video_status)
        # the dub is only heard: never decode its picture (a cover in an .mp4 can stop the sound)
        self._audio.tracksChanged.connect(self._choose_tracks)
        self._video.tracksChanged.connect(self._choose_video_track)

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(_SYNC_INTERVAL_MS)
        self._sync_timer.timeout.connect(self._correct_drift)

    # -- UI ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self._play_btn = QPushButton(ui_text("Play"))
        self._play_btn.clicked.connect(self.toggle)

        self._seek_slider = self.slider_class(Qt.Orientation.Horizontal)
        self._seek_slider.sliderMoved.connect(self.seek_ms)

        self._vol = ResetSlider(0, 100, 90)
        self._vol.setMaximumWidth(120)
        self._vol.valueChanged.connect(lambda _: self._set_volumes())
        self._set_volumes()

        self._preview_note = QLabel(
            ui_text("Preview tempo is applied without pitch correction — export preserves pitch."))
        self._preview_note.setStyleSheet("color: #a0a0a0; font-size: 10px;")
        self._preview_note.setVisible(False)   # shown when tempo != 1

        self.controls = controls = QHBoxLayout()
        controls.addWidget(self._play_btn)
        controls.addWidget(self._seek_slider, 1)
        controls.addWidget(self._vol)

        root = QVBoxLayout(self)
        root.addWidget(self._video_widget, 1)
        root.addWidget(self._preview_note)
        root.addLayout(controls)

    def _show_playing(self, playing: bool) -> None:
        self._play_btn.setText(ui_text("Pause" if playing else "Play"))

    # -- public API ----------------------------------------------------------
    def _choose_tracks(self) -> None:
        """The dub's player plays one audio track of its file and no picture."""
        self._audio.setActiveVideoTrack(-1)
        if self._dub_track < len(self._audio.audioTracks()):
            self._audio.setActiveAudioTrack(self._dub_track)

    def _choose_video_track(self) -> None:
        if self._video_track is not None and self._video_track < len(self._video.audioTracks()):
            self._video.setActiveAudioTrack(self._video_track)

    def set_video_track(self, track: int) -> None:
        """Which of the video's audio tracks is heard."""
        self._video_track = track
        self._choose_video_track()

    def load(self, video_path: str, audio_path: str, track: int = 0) -> None:
        """``track``: which audio track of ``audio_path`` is the dub."""
        self.stop()
        self._ended = False
        self._dub_track = track
        # an empty path clears that source: a new project must not play the previous one's dub
        self._video.setSource(QUrl.fromLocalFile(video_path))
        self._audio.setSource(QUrl.fromLocalFile(audio_path))
        self._choose_tracks()                     # the same file again: tracksChanged doesn't come
        self._audio.setPlaybackRate(self._tempo)  # source change can reset rate
        if video_path:
            self._video.pause()                   # a stopped player shows no picture

    def set_video_muted(self, muted: bool) -> None:
        self._video_out.setMuted(muted)
        self._set_volumes()

    def set_dub_muted(self, muted: bool) -> None:
        self._audio_out.setMuted(muted)
        self._set_volumes()

    def set_gain(self, lane: str, db: int) -> None:
        """Make the "video" or the "dub" louder or quieter (not in the export)."""
        self._gain[lane] = db
        self._set_volumes()

    def _set_volumes(self) -> None:
        """Qt can't play louder than the file: next to a lane that is made louder, the other gets quieter."""
        outs = {"video": (self._video_out, 1.0), "dub": (self._audio_out, self._vol.value() / 100)}
        most = max([0, *(self._gain[lane] for lane, (out, _) in outs.items() if not out.isMuted())])
        for lane, (out, volume) in outs.items():
            out.setVolume(min(1.0, volume * 10 ** ((self._gain[lane] - most) / 20)))

    def set_offset(self, offset_ms: float) -> None:
        """Update the fixed ms offset and immediately resync audio if playing."""
        self._offset_ms = offset_ms
        self._apply_offset_now()

    def set_keep_pitch(self, keep: bool) -> None:
        """Keep the voice's pitch at other speeds (True) or let it change with the speed (False)."""
        if keep == self._keep_pitch:
            return
        self._keep_pitch = keep
        if self._can_compensate:
            self._audio.setPitchCompensation(keep)
            self.pitch_compensation = bool(self._audio.pitchCompensation())
        self._update_note()

    def plays_speed_right(self) -> bool:
        """Whether the player itself can play the dub at another speed the way the export will."""
        return self.pitch_compensation or not self._keep_pitch

    def _update_note(self) -> None:
        self._preview_note.setVisible(abs(self._tempo - 1.0) > 1e-6 and not self.plays_speed_right())

    def set_tempo(self, tempo: float) -> None:
        """Apply the combined FPS/stretch tempo to the audio playback rate."""
        tempo = max(0.0625, tempo)  # avoid zero/negative; backends clamp extremes anyway
        if abs(tempo - self._tempo) < 1e-6:
            return
        self._tempo = tempo
        self._audio.setPlaybackRate(tempo)
        self._update_note()
        # Position mapping changed; resync audio to the current video position.
        self._apply_offset_now()

    def toggle(self) -> None:
        if self._video.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        if self._ended or self._video.position() >= self._video.duration():
            self._video.setPosition(0)            # from the end: again from the start
        self._ended = False
        self._reset_sync_state()
        self._apply_offset_now()
        self._video.play()
        # start audio only once video has a valid position
        QTimer.singleShot(80, self._start_audio_sync)
        self._sync_timer.start()
        self._show_playing(True)

    def pause(self) -> None:
        self._sync_timer.stop()
        self._video.pause()
        self._audio.pause()
        self._show_playing(False)

    def stop(self) -> None:
        self._sync_timer.stop()
        self._video.stop()
        self._audio.stop()
        self._show_playing(False)

    def swap_audio(self, path: str, track: int = 0) -> None:
        """Replace only the dub audio (e.g. a prepared preview file) without stopping the picture."""
        v_playing = self._video.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self._audio.stop()
        self._dub_track = track
        self._audio.setSource(QUrl.fromLocalFile(path))
        self._choose_tracks()                     # the same file again: tracksChanged doesn't come
        self._audio.setPlaybackRate(self._tempo)
        self._reset_sync_state()
        if v_playing:
            # give the new source a moment to open, then start it at the right place
            QTimer.singleShot(120, self._apply_offset_now)
        else:
            self._apply_offset_now()

    def seek_ms(self, ms: int) -> None:
        self._ended = False
        self._video.setPosition(ms)
        # allow the video player to process the seek before syncing audio
        QTimer.singleShot(60, self._apply_offset_now)

    # -- internals -----------------------------------------------------------
    def _target_audio_pos(self) -> int:
        """Source-audio position (ms) matching the current video position.

        Output dub time  o = video_pos - offset   (offset delays the dub).
        The source mp3 is played at ``tempo``x, and export compresses source by
        the same factor (output = source / tempo), so source = o * tempo.
        """
        out_time = self._video.position() - self._offset_ms
        return int(out_time * self._tempo)

    def _apply_offset_now(self) -> None:
        """Seek audio to the correct position relative to current video position.

        Uses pause → seek → play to avoid QMediaPlayer bugs where setPosition
        is silently ignored on some backends while the player is in Playing state.
        """
        if self._seeking:
            return
        target = self._target_audio_pos()
        was_playing = (
            self._audio.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )
        video_playing = (
            self._video.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )

        if target < 0:
            if was_playing:
                self._audio.pause()
            return

        self._seeking = True
        try:
            if was_playing:
                self._audio.pause()
            self._audio.setPosition(max(0, target))
            if video_playing:
                self._audio.play()
        finally:
            self._seeking = False

    def _start_audio_sync(self) -> None:
        """Called shortly after play() to let video settle before starting audio."""
        if self._video.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._apply_offset_now()

    def _correct_drift(self) -> None:
        """Periodic drift check that never interrupts the sound.

        Position reports jitter by tens of ms, so re-seeking the audio on every small difference makes
        the sound stutter. Only a drift that persists for several checks is corrected, and it is
        corrected by moving the VIDEO to the audio, unless the sound has stopped: then the sound is
        started again (moving the video back to it would repeat the same spot forever).
        """
        a, v = self._audio, self._video
        playing = QMediaPlayer.PlaybackState.PlayingState
        if v.playbackState() != playing:
            return
        target = self._target_audio_pos()          # where the dub audio should be now (ms)
        dur = a.duration()
        if target < 0:                             # the dub has not started yet at this point
            if a.playbackState() == playing:
                a.pause()
            return
        if dur and target >= dur:                  # past the end of the dub
            return
        if a.playbackState() != playing:           # reached the point where the dub starts
            a.setPosition(int(target))
            a.play()
            self._reset_sync_state()
            return
        pos = a.position()
        stalled, self._last_audio_pos = pos == self._last_audio_pos, pos
        drift = pos - target
        if abs(drift) <= _DRIFT_THRESHOLD_MS:
            self._drift_hits = 0
            return
        self._drift_hits += 1
        if self._drift_hits < _DRIFT_PERSIST:
            return
        self._drift_hits = 0
        if stalled:
            log.info("Dub sound stopped at %d ms; restarting it at %d ms", pos, target)
            self._apply_offset_now()
            return
        tempo = self._tempo or 1.0
        v.setPosition(int(a.position() / tempo + self._offset_ms))

    def _reset_sync_state(self) -> None:
        self._drift_hits = 0
        self._last_audio_pos = -1

    def _on_video_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:       # stay at the last picture, and stop the dub too
            # first: pause() alone would go to the start. Not to the end: there is no picture if the sound is longer
            self._video.setPosition(self._picture_ms + 1)       # at its very start the one before it shows
            self._ended = True
            self.pause()

    def _on_picture(self, frame: QVideoFrame) -> None:
        if frame.isValid() and frame.startTime() >= 0:
            self._picture_ms = frame.startTime() // 1000

    def _on_video_position(self, ms: int) -> None:
        if not self._seek_slider.isSliderDown():
            self._seek_slider.setValue(ms)
        self.positionChanged.emit(ms / 1000.0)
