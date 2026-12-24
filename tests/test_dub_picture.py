"""The dub's own picture: in the corner or see-through over the video, always at the matching place."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QObject, QPoint, QRectF, QSettings, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QImage
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.core.scene_match import Difference, Line, SceneMatch
from synchron.core.video_processor import probe
from synchron.models import MediaInfo
from synchron.ui.dub_picture import DubPicture, DubPlace, DubStream, Hold, PictureView, corner, dub_place, fitted
from synchron.ui.scenes import look_at, result_lines
from synchron.ui.window import MainWindow

CUTS = [{"src": 100.0, "gap_ms": -20000.0}, {"src": 200.0, "gap_ms": 5000.0}]


# ------------------------------------------------------------------ which picture
@pytest.mark.parametrize("video, dub", [(4.9, None), (5, 0), (50, 45), (106, 121), (186, 200), (195, 205)])
def test_the_picture_follows_offset_and_cuts(video, dub):
    place = dub_place(video, 5000, 1.0, CUTS, 0.0)
    assert (place and place.second) == (dub if dub is None else pytest.approx(dub))


def test_speed_and_a_late_sound_count():
    place = dub_place(105, 5000, 0.96, [], 0.5)
    assert place.second == pytest.approx(96.5) and place.rate == 0.96


def test_at_a_difference_the_dub_goes_on_past_the_cut():
    hold = Hold(105, 100, 1.0, 20)
    assert dub_place(110, 5000, 1.0, CUTS, 0.0, hold).second == 105      # the scene only the dub has
    assert dub_place(130, 5000, 1.0, CUTS, 0.0, hold).second == 145      # after it: as in the export


def test_results_show_the_scene_that_one_lacks():
    m = SceneMatch(1.0, 0.0, [Difference(200, 190, 7), Difference(100, 95, -12)], [Line(0, 40, 0.96, 3.0)])
    holds = [h for h, *_ in result_lines(m)]
    assert [(h.video_s, h.dub_s, h.length) for h in holds] == [(0, 3, 40), (100, 95, 12), (200, 190, 7)]
    assert 100 < look_at(holds[1]) < 101


# ------------------------------------------------------------------ where it is drawn
def test_corner_and_fit_keep_the_shape():
    area = QRectF(0, 0, 1000, 500)
    small, big = corner(QSizeF(640, 480), area), fitted(QSizeF(640, 480), area)
    assert small.right() == 990 and small.top() == 10 and small.width() <= 300
    assert small.width() / small.height() == pytest.approx(4 / 3) == big.width() / big.height()
    assert big.height() == 500 and big.center() == area.center()


def filled(color: str, w=64, h=36) -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(color))
    return img


def test_a_click_lays_it_over_the_video_and_back():
    QApplication.instance() or QApplication([])
    v = PictureView()
    v.resize(640, 360)
    v._video = filled("red")
    v.set_dub(filled("blue"))
    v.set_opacity(0.25)

    def at(x, y):
        c = v.grab().toImage().pixelColor(x, y)
        return c.red(), c.blue()

    left, inside = QPoint(100, 300), v.dub_rect().center().toPoint()
    assert at(100, 300) == (255, 0) and at(inside.x(), inside.y()) == (0, 255)
    QTest.mouseClick(v, Qt.MouseButton.LeftButton, pos=left)            # beside it
    assert not v.over
    QTest.mouseClick(v, Qt.MouseButton.LeftButton, pos=inside)
    assert v.over and at(100, 300) == pytest.approx((191, 64), abs=3)
    QTest.mouseClick(v, Qt.MouseButton.LeftButton, pos=left)            # anywhere on the large one
    assert not v.over and at(100, 300) == (255, 0)


def wait_for(ready, seconds=20):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "took too long"
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    """Brighter every second; a key picture every 4 s; its time starts late."""
    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    ts = tmp_path_factory.mktemp("rec") / "d.ts"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x48:r=25:d=20,format=gray,"
                    "geq=lum='16+10*floor(T)'", "-pix_fmt", "yuv420p", "-c:v", "mpeg2video", "-g", "100", "-q:v", "2",
                    "-output_ts_offset", "1000", str(ts)], check=True)
    return str(ts)


def level(second: float) -> int:
    return 16 + 10 * int(second)


def test_a_10_bit_video_has_the_right_colours(tmp_path):
    path = tmp_path / "ten.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x36:r=30:d=1", "-c:v", "ffv1",
                    "-pix_fmt", "yuv420p10le", str(path)], check=True)
    s, seen = DubStream("ffmpeg", str(path), 0.0), []
    s.start()
    wait_for(lambda: seen.append(s.take(0.0)) or seen[-1])
    s.stop()
    assert s.wait(5000)
    c = seen[-1].pixelColor(30, 20)
    assert seen[-1].width() == 64 and c.red() > 240 and c.green() < 15 and c.blue() < 15


def test_an_hdr_video_is_not_washed_out(tmp_path):
    path = tmp_path / "hdr.mkv"         # white at 100 nits, as HDR10 writes it
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=64x36:r=30:d=1,format=yuv420p10le,"
                    "geq=lum=509:cb=512:cr=512", "-c:v", "ffv1", "-color_primaries", "bt2020", "-color_trc",
                    "smpte2084", "-colorspace", "bt2020nc", str(path)], check=True)
    assert probe(SimpleNamespace(ffprobe="ffprobe"), str(path)).hdr
    levels = []
    for hdr in (False, True):
        s, seen = DubStream("ffmpeg", str(path), 0.0, hdr), []
        s.start()
        wait_for(lambda s=s, seen=seen: seen.append(s.take(0.0)) or seen[-1])
        s.stop()
        assert s.wait(5000)
        levels.append(seen[-1].pixelColor(30, 20).red())
    assert levels[0] < 140 and levels[1] > 200


def test_the_stream_is_exact_between_key_pictures_and_stops(recording):
    QApplication.instance() or QApplication([])
    for start in (0.0, 3.5, 7.5, 13.5):
        s = DubStream("ffmpeg", recording, start)
        s.start()
        for second in (start, start + 1, start + 3):        # the last one is further than what is kept ready
            assert s.covers(second)
            seen = []
            wait_for(lambda second=second, seen=seen: seen.append(s.take(second)) or (
                any(seen) and s._at >= second - 0.02))
            last = [i for i in seen if i is not None][-1]
            assert last.pixelColor(30, 20).red() == pytest.approx(level(second), abs=3)
        assert not s.covers(start) and not s.covers(start + 15)
        wait_for(lambda s=s: len(s._pictures) == 20)        # full: it waits, and must still end
        s.stop()
        assert s.wait(5000)


@pytest.mark.parametrize("ext", ["mkv", "mp4"])
def test_the_first_picture_is_exact_around_a_key_picture(tmp_path, ext):
    path = tmp_path / f"d.{ext}"                            # key pictures at 0, 4 and 8 s, with B-frames
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x48:r=25:d=10,format=gray,"
                    "geq=lum='16+10*floor(T)'", "-pix_fmt", "yuv420p", "-c:v", "mpeg4", "-g", "100", "-bf", "2",
                    "-q:v", "2", str(path)], check=True)
    for start in (3.9, 4.0, 4.1, 7.5):
        s, seen = DubStream("ffmpeg", str(path), start), []
        s.start()
        wait_for(lambda s=s, start=start, seen=seen: seen.append(s.take(start)) or seen[-1])
        s.stop()
        assert s.wait(5000)
        assert seen[-1].pixelColor(30, 20).red() == pytest.approx(level(start), abs=3)


class FakePlayer(QObject):
    positionChanged = Signal(int)  # noqa: N815
    playbackStateChanged = Signal(object)  # noqa: N815
    ms, state = 0, QMediaPlayer.PlaybackState.PausedState

    def position(self):
        return self.ms

    def playbackState(self):  # noqa: N802
        return self.state


def test_no_wait_at_a_cut_while_playing(recording):
    QApplication.instance() or QApplication([])
    player, view, streams = FakePlayer(), PictureView(), []

    def start(s):
        streams.append(s)
        s.start()

    dub = DubPicture(player, view, lambda t: DubPlace(t if t < 4 else t + 8, 1.0), start, "ffmpeg")
    dub.show(recording)
    wait_for(lambda: view._dub is not None and not view.waiting)            # paused: the picture itself
    player.ms = 3960                                                        # paused: small steps back count too
    player.positionChanged.emit(3960)
    wait_for(lambda: view._dub.pixelColor(30, 20).red() > 40)
    player.ms = 2960
    player.positionChanged.emit(2960)
    player.ms = 2900
    player.positionChanged.emit(2900)
    wait_for(lambda: view._dub.pixelColor(30, 20).red() < 40 and not view.waiting)
    player.ms = 0
    player.positionChanged.emit(0)
    wait_for(lambda: view._dub.pixelColor(30, 20).red() < 20 and not view.waiting)
    streams_before = len(streams)
    player.state = QMediaPlayer.PlaybackState.PlayingState
    for ms in range(0, 4000, 40):
        player.ms = ms
        player.positionChanged.emit(ms)
        QApplication.processEvents()
        if ms == 2600:
            wait_for(lambda: dub._next is not None and dub._next._newest > 12.2)
        time.sleep(0.002)
    assert len(streams) == streams_before + 1
    player.ms = 4100
    player.positionChanged.emit(4100)                                       # past the cut, at once
    assert view._dub.pixelColor(30, 20).red() == pytest.approx(level(12.1), abs=3) and not view.waiting
    assert len(streams) == streams_before + 1
    dub.show("")
    assert all(s.wait(5000) for s in streams)


# ------------------------------------------------------------------ the window
@pytest.fixture
def window(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)      # not the user's
    w.dub_bar.switch.setChecked(False)
    monkeypatch.setattr(w, "_probe", lambda p: MediaInfo(p, duration=600, fps=25, has_audio=True,
                                                         has_video=not p.endswith("mp3")))
    for quiet in ("_remember_dir", "_load_waveform", "_reload_preview", "_schedule_preview", "_start_worker"):
        monkeypatch.setattr(w, quiet, lambda *a, **k: None)
    w._autosave.timeout.disconnect()
    w.set_video("v.mkv")
    w.set_dub("d.ts")
    yield w
    w.dub_picture.show("")
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


def shown(w) -> tuple[bool, bool, str]:
    return w.player.view.isVisibleTo(w.player), w.player._video_widget.isVisibleTo(w.player), w.dub_picture._path


def test_the_option_swaps_the_picture_and_is_remembered(window):
    assert shown(window) == (False, True, "")
    window.dub_bar.switch.setChecked(True)
    assert shown(window) == (True, False, "d.ts")
    window.dub_bar.slider.setValue(70)
    assert window.player.view.opacity == 0.7
    assert window.settings.value("dub_picture") == "true" and int(window.settings.value("dub_picture_opacity")) == 70
    window.dub_bar.switch.setChecked(False)
    assert shown(window) == (False, True, "")


def test_a_dub_without_pictures_has_no_option(window):
    window.dub_bar.switch.setChecked(True)
    window.set_dub("d.mp3")
    assert not window.dub_bar.isVisibleTo(window) and shown(window) == (False, True, "")
    window.set_dub("other.ts")
    assert shown(window) == (True, False, "other.ts")


def test_a_click_on_a_result_shows_both_scenes(window):
    window.scene_box._finish(SceneMatch(1.0, 0.0, [Difference(100, 95, -12)]), "")
    box = window.scene_box.list
    box.itemActivated.emit(box.item(0))
    assert window.dub_bar.switch.isChecked() and shown(window)[0]
    assert window._dub_place(105).second == pytest.approx(100)      # straight on, whatever the offset is
    assert window._dub_place(300).second == pytest.approx(300)      # elsewhere: the project's own settings
