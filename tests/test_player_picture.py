"""The video shows a picture before the first play and after its end, and the dub stops with it."""
from __future__ import annotations

import shutil
import subprocess
import time

import pytest
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication

from synchron.ui.player import Player

FFMPEG = shutil.which("ffmpeg")
State = QMediaPlayer.PlaybackState


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_a_picture_before_the_first_play_and_after_the_end(tmp_path):
    app = QApplication.instance() or QApplication([])
    video, dub = str(tmp_path / "v.mkv"), str(tmp_path / "d.wav")
    ff = [FFMPEG, "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run([*ff, "testsrc=d=1:s=320x240", "-pix_fmt", "yuv420p", video], check=True)
    subprocess.run([*ff, "sine=d=30", dub], check=True)
    p = Player()
    sink = p._video.videoSink()

    def wait(done) -> bool:
        end = time.monotonic() + 10
        while not done() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        return done()

    p.load(video, dub)
    assert wait(lambda: sink.videoFrame().isValid())
    p.play()
    assert wait(lambda: p._video.position() >= p._video.duration() > 0 and not p._playing)
    assert wait(lambda: sink.videoFrame().isValid()) and p._audio.playbackState() != State.PlayingState
    p.play()                                            # again from the start
    assert wait(lambda: 0 < p._video.position() < p._video.duration())
    p.stop()
    p.deleteLater()
