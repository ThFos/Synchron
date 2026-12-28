"""Find black screens: its results come also when the section is closed, and only for the video that is open."""
from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.i18n import tr
from synchron.ui.cuts import black_cuts, faded
from synchron.ui.window import MainWindow

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture
def window(tmp_path):
    QApplication.instance() or QApplication([])
    video = str(tmp_path / "v.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x36:r=25:d=6", "-vf",
                    "drawbox=enable='between(t,2,4)':color=black:t=fill", "-c:v", "mpeg4", video], check=True)
    w = MainWindow(load_config())
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)      # not the user's
    w._autosave.timeout.disconnect()
    w.set_video(video, mark=False)
    w.show()
    w.cuts_section.set_expanded(True)
    yield w
    w._cancel_black()
    assert all(job.wait(10000) for job in list(w._workers))
    w.hide()
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


def finish(w) -> None:
    assert w._black_worker.wait(10000)
    QTest.qWait(50)


def test_the_results_are_there_when_the_section_opens_again(window):
    window.cuts_section.set_expanded(False)
    QTest.qWait(500)                    # it closes slowly
    window.detect_black()
    finish(window)
    assert window.black_list.count() == 1 and not window.black_list.isHidden()


def test_another_video_ends_the_search(window):
    window.detect_black()
    window.set_video(window.profile.video_path, mark=False)
    finish(window)
    assert window.black_box.isHidden() and window.detect_btn.isEnabled()


def test_the_button_says_cancel_again(window):
    window._on_black_done([])
    assert window.black_cancel.text() == "OK"
    window.detect_black()
    assert window.black_cancel.text() == tr("cut.cancel")


def test_a_failed_search_leaves_nothing_open(window, monkeypatch):
    errors = []
    monkeypatch.setattr(window, "_error", errors.append)
    window.profile.video_path += ".gone"
    window.detect_black()
    finish(window)
    assert len(errors) == 1 and window.black_box.isHidden() and window.detect_btn.isEnabled()


def test_every_black_screen_is_cut_and_only_what_the_dub_lacks_is_added():
    blacks, dub = [(10, 12), (30, 31), (50, 53), (70, 72)], [(9, 10.5), (28.6, 29.6), (48.5, 52.5)]
    found = black_cuts(blacks, dub, [], 1000, 1.0)
    assert [(at[0], cut["src"], cut["gap_ms"]) for at, cut, _ in found] == [(10, 9, 500), (30, 28.6, 0), (50, 48.5, -1000),
                                                                             (70, 69.5, 2000)]
    assert black_cuts(blacks, dub, [cut for _, cut, _ in found], 1000, 1.0) == []      # not twice


def test_a_cut_waits_until_the_sound_has_faded():
    t = np.arange(0, 20, 0.005)
    level = np.where(t < 10, 0.5, 0.5 * np.exp(-5 * (t - 10))) + 0.001 + 0.4 * (t > 11.2)      # then a voice
    assert 10.8 < faded(level, 200, 10.0, 1.5) < 11.2
    assert faded(level, 200, 5.0, 1.5) == 5.0 and faded(level, 200, 19.99, 1.5) == 19.99
    (_, cut, _), = black_cuts([(10, 13)], [], [], 0, 1.0, (level, 200))
    assert 10.8 < cut["src"] < 11.2 and cut["gap_ms"] == 3000


def test_a_black_screen_in_both_is_cut_only_in_a_silence():
    t = np.arange(0, 60, 0.005)
    beats = 0.3 + 0.2 * np.sin(12 * t)                  # music: it gets lower and louder all the time
    level = np.where((t > 21.3) & (t < 22.7), 0.005, beats)
    blacks = [(20, 23), (40, 43)]
    (_, cut, good), (_, _, over_music) = black_cuts(blacks, blacks, [], 0, 1.0, (level, 200))
    assert good and 21.3 < cut["src"] < 22.7 and cut["gap_ms"] == 0
    assert not over_music


def test_the_dubs_picture_is_searched_too(window, tmp_path):
    dub = str(tmp_path / "d.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x36:r=25:d=5", "-f", "lavfi", "-i",
                    "sine=d=5", "-vf", "drawbox=enable='between(t,2,3)':color=black:t=fill", "-c:v", "mpeg4", dub],
                   check=True)
    window.set_dub(dub, mark=False)
    window.detect_black()
    finish(window)
    finish(window)
    window._add_black_cuts()
    (cut,) = window.cuts
    assert 1.9 < cut["src"] < 3.1 and cut["gap_ms"] == pytest.approx(1000, abs=90)
