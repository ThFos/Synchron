"""An export doesn't take away the picture and the place of the preview."""
from __future__ import annotations

import shutil
import subprocess
import time

import pytest
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.ui.window import MainWindow


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_picture_and_the_place_stay(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    film = str(tmp_path / "film.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=4:s=64x48", "-f", "lavfi", "-i", "sine=d=4",
                    "-pix_fmt", "yuv420p", film], check=True)
    w = MainWindow(load_config())
    monkeypatch.setattr(w, "_on_export_done", lambda _: w._export_finished())       # no message box

    def wait(done) -> bool:
        end = time.monotonic() + 20
        while not done() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        return done()

    w.set_video(film)
    w.set_dub(film)
    video = w.player._video
    assert wait(lambda: not w._workers and video.duration() > 0)
    w.player.show_still(2000)
    assert wait(lambda: video.videoSink().videoFrame().isValid() and video.position() == 2000)
    w._start_export(w.profile, str(tmp_path / "out.mkv"))
    assert wait(lambda: not w._exporting() and not w._workers) and (tmp_path / "out.mkv").exists()
    assert video.position() == 2000 and video.videoSink().videoFrame().isValid()
    w.setWindowModified(False)
    w.deleteLater()
