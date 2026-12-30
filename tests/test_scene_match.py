"""Comparing the scenes of the video and the dub: speed, offset and scenes that only one of them has."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem

from synchron.config import load_config
from synchron.core import scene_match as sm
from synchron.core import sync_engine
from synchron.core.ffmpeg_utils import FFmpegError, run_streaming
from synchron.models import MediaInfo, SyncSettings
from synchron.ui.cuts import video_pos_of_src
from synchron.ui.scenes import matched_settings, result_lines, summary
from synchron.ui.window import MainWindow

PAL = 23.976 / 25


# ------------------------------------------------------------------ made-up films
def film(times: np.ndarray, seed: int = 1, w: int = 32, h: int = 24) -> np.ndarray:
    """Pictures of an endless film at ``times`` (s): scenes of 1.5-5 s with something moving in each."""
    ends = np.cumsum(np.random.default_rng(seed).uniform(1.5, 5.0, 1000))
    scene = np.searchsorted(ends, times, "right")
    y, x = np.linspace(0, 1, h), np.linspace(0, 1, w)
    out = np.empty((len(times), h, w), np.uint8)
    for i in np.unique(scene):
        r = np.random.default_rng([seed, i])
        at = np.nonzero(scene == i)[0]
        age = (times[at] - (ends[i - 1] if i else 0.0))[:, None]
        img = np.zeros((len(at), h, w))
        for _ in range(6):                      # soft spots that drift
            (cx, cy), (vx, vy) = r.uniform(0, 1, 2), r.uniform(-0.06, 0.06, 2)
            across, down = (np.exp(-(p - c - v * age) ** 2 / 0.03) for p, c, v in ((x, cx, vx), (y, cy, vy)))
            img += r.uniform(-1, 1) * down[:, :, None] * across[:, None, :]
        out[at] = np.clip(128 + 90 * img, 0, 255)
    return out


def edited(parts: list[tuple[float, float, float]], fps: float = sm.FPS) -> np.ndarray:
    """Film seconds shown by a version made of ``parts``: (from, to, speed)."""
    return np.concatenate([np.arange(a, b, speed / fps) for a, b, speed in parts])


def compare(video_parts, dub_parts, **kw) -> sm.SceneMatch:
    return sm.match_features(sm.features(film(edited(video_parts))), sm.features(film(edited(dub_parts))), **kw)


def dub_error(match: sm.SceneMatch, video_s: float, dub_s: float) -> float:
    """How far from ``video_s`` the export plays the dub's second ``dub_s``."""
    return abs(video_pos_of_src(match.cuts(), dub_s, match.offset_ms, match.tempo) - video_s)


def test_the_same_film_needs_nothing():
    m = compare([(0, 200, 1)], [(0, 200, 1)])
    assert m.tempo == 1.0 and abs(m.offset_ms) < 60 and not m.differences and not m.other_speed


def test_offset_and_scenes_missing_on_either_side():
    # the video starts 5 s earlier, lacks film 100-112 and has 200-207, which the dub lacks
    m = compare([(0, 100, 1), (112, 300, 1)], [(5, 200, 1), (207, 300, 1)])
    assert m.tempo == 1.0 and m.offset_ms == pytest.approx(5000, abs=60)
    only_dub, only_video = m.differences
    assert (only_dub.video_s, only_dub.dub_s, only_dub.gap_s) == pytest.approx((100, 95, -12), abs=0.25)
    assert (only_video.video_s, only_video.dub_s, only_video.gap_s) == pytest.approx((188, 195, 7), abs=0.25)
    assert dub_error(m, 50, 45) < 0.1 and dub_error(m, 150, 157) < 0.1 and dub_error(m, 250, 250) < 0.1


def test_a_25_fps_recording_with_an_extra_scene():
    m = compare([(0, 150, 1), (170, 400, 1)], [(0, 400, 1 / PAL)])
    assert m.tempo == pytest.approx(PAL)
    assert len(m.differences) == 1 and m.differences[0].gap_s == pytest.approx(-20, abs=0.15)
    assert dub_error(m, 100, 100 * PAL) < 0.1 and dub_error(m, 330, 350 * PAL) < 0.1


@pytest.mark.parametrize("video_fps", [23.976, 24.0])
def test_almost_equal_speeds_are_told_apart(video_fps):
    m = compare([(0, 500, 1)], [(0, 500, 25 / video_fps)])
    assert m.tempo == pytest.approx(video_fps / 25, abs=1e-5) and not m.differences


def test_what_follows_a_long_part_without_a_match_is_found():
    times = np.arange(0, 800, 4.0)
    options = [[(t + 3, 0.9)] if t < 200 or t > 500 else [] for t in times]
    assert sm._best_path(times, options) == [(t, t + 3) for t in times if t < 200 or t > 500]


@pytest.mark.parametrize("speed", [1, 1 / PAL])
@pytest.mark.parametrize("gap", [0.12, -0.2])
def test_a_small_jump_is_found(speed, gap):
    times = np.arange(3, 400, speed / sm.FPS)
    dub = film(np.where(times < 200, times, times + gap))
    m = sm.match_features(sm.features(film(edited([(0, 400, 1)]))), sm.features(dub))
    assert [d.gap_s for d in m.differences] == pytest.approx([gap], abs=0.03)
    assert m.differences[0].video_s == pytest.approx(200, abs=6)
    assert dub_error(m, 100, 97 / speed) < 0.03 and dub_error(m, 300, (297 - gap) / speed) < 0.03


@pytest.mark.parametrize("off", [1.0004, 0.999])
def test_a_speed_slightly_off_the_standard_one_is_measured(off):
    m = compare([(0, 1200, 1)], [(0, 1200, off / PAL)])
    assert m.tempo == pytest.approx(PAL / off, abs=5e-5) and not m.differences
    assert max(dub_error(m, s, s * PAL / off) for s in (50, 600, 1150)) < 0.06


def test_a_part_with_another_speed_is_reported():
    m = compare([(0, 400, 1)], [(0, 80, 1), (80, 400, 1 / PAL)])
    assert m.tempo == pytest.approx(PAL)
    assert len(m.other_speed) == 1
    part = m.other_speed[0]
    assert part.tempo == 1.0 and part.first < 10 and part.last == pytest.approx(80, abs=8)
    assert dub_error(m, 300, 80 + 220 * PAL) < 0.1        # the rest is still right


def test_the_dubs_time_starts_at_its_first_sound():
    m = compare([(0, 200, 1)], [(0, 200, 1)], dub_delay=0.5)
    assert m.offset_ms == pytest.approx(500, abs=60)


def test_black_bars_dont_count():
    pictures = film(edited([(0, 120, 1)]))
    boxed = np.zeros_like(pictures)
    boxed[:, :, 4:28] = pictures[:, :, np.linspace(0, 31, 24).round().astype(int)]
    m = sm.match_features(sm.features(pictures), sm.features(boxed))
    assert m.matched > 0.9 and abs(m.offset_ms) < 60


def test_another_film_is_refused():
    with pytest.raises(sm.NoMatch):
        sm.match_features(sm.features(film(edited([(0, 150, 1)]))), sm.features(film(edited([(0, 150, 1)]), seed=2)))


@pytest.mark.parametrize("seconds", [0, 3])
def test_too_short_or_black_is_refused(seconds):
    black = np.zeros((900, 24, 32), np.uint8)
    with pytest.raises(sm.NoMatch):
        sm.match_features(sm.features(film(edited([(0, seconds, 1)]))), sm.features(black))


# ------------------------------------------------------------------ what applying sets
def test_fps_pair_prefers_the_videos_own_fps():
    assert sm.fps_pair(PAL, 23.976) == (23.976, 25.0)
    assert sm.fps_pair(PAL, 29.97) == (23.976, 25.0)       # telecined film
    assert sm.fps_pair(1.0, 25.0) is None and sm.fps_pair(0.98, 25.0) is None


@pytest.mark.parametrize("tempo", [PAL, 0.98, 1.0])
def test_the_settings_give_the_found_speed(tempo):
    old = SyncSettings(offset_ms=9, enable_time_stretch=True, stretch_factor=1.5, locked_start=3.0,
                       cuts=[{"src": 1.0, "gap_ms": 5.0}], preserve_pitch=False)
    new = matched_settings(old, sm.SceneMatch(tempo, 5000.0, [sm.Difference(100, 95, -12)]), 29.97)
    assert sync_engine.build_plan(new).tempo == pytest.approx(tempo)
    assert new.offset_ms == 5000 and new.cuts == [{"src": 95, "gap_ms": -12000.0}]
    assert new.locked_start is None and new.preserve_pitch is False


# ------------------------------------------------------------------ with ffmpeg
def write_video(path, parts, fps: int) -> None:
    pictures = film(edited(parts, fps), w=64, h=48)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "64x48", "-r", str(fps),
                    "-i", "-", "-pix_fmt", "yuv420p", "-c:v", "mpeg4", "-q:v", "3", str(path)],
                   input=pictures.tobytes(), check=True)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_real_files(tmp_path):
    video, dub = tmp_path / "v.mp4", tmp_path / "d.mkv"
    write_video(video, [(0, 40, 1), (50, 90, 1)], 24)
    write_video(dub, [(3, 90, 1)], 25)
    seen = []
    m = sm.compare_scenes("ffmpeg", str(video), str(dub), 80, 87, on_progress=seen.append)
    assert m.tempo == 1.0 and m.offset_ms == pytest.approx(3000, abs=80)
    assert [d.gap_s for d in m.differences] == pytest.approx([-10], abs=0.15)
    assert seen == sorted(seen) and 0.95 < seen[-1] <= 1
    with pytest.raises(FFmpegError):
        sm.read_pictures("ffmpeg", str(video), cancelled=lambda: True)
    with pytest.raises(FFmpegError):
        sm.read_pictures("ffmpeg", str(tmp_path / "missing.mp4"))


@pytest.mark.parametrize("cpu_s, gpu_s, faster", [(3, 5, False), (5, 3, True), (5, None, False)])
def test_the_faster_way_to_read_is_found(monkeypatch, cpu_s, gpu_s, faster):
    now, first = [0.0], []

    def run(cmd, on_data, cancelled):
        gpu = "-hwaccel" in cmd
        if gpu and gpu_s is None:
            raise FFmpegError("no such device")
        now[0] += gpu_s if gpu else cpu_s if first else 60      # the first time the disk is slow
        first.append(gpu)
    monkeypatch.setattr(sm, "run_streaming", run)
    monkeypatch.setattr(sm.time, "monotonic", lambda: now[0])
    assert sm.gpu_is_faster("ffmpeg", "film.mkv", 6000.0) is faster
    assert sm.gpu_is_faster("ffmpeg", "short.mkv", 60.0) is False


def test_the_processor_reads_what_the_graphics_card_cannot(monkeypatch):
    used = []

    def read(ffmpeg, path, on_seconds, cancelled, gpu, start=0.0):
        if gpu:
            raise FFmpegError("hardware decoding failed")
        return np.zeros((500, sm._H, sm._W), np.uint8)
    monkeypatch.setattr(sm, "read_pictures", read)
    with pytest.raises(sm.NoMatch):                 # black pictures
        sm.compare_scenes("ffmpeg", "a.mkv", "b.mkv", 50, 50, reader="gpu", on_reader=used.append)
    assert used == ["gpu", "gpu", "cpu"] * 2


@pytest.mark.parametrize("platform, stream, way, layout", [
    ("win32", "Video: hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/smpte2084)", "d3d11va", "p010"),
    ("win32", "Video: h264 (High), yuv420p(progressive)", "d3d11va", "nv12"),
    ("darwin", "", "auto", ""),
])
def test_only_the_compared_pictures_are_copied_from_the_graphics_card(monkeypatch, platform, stream, way, layout):
    sm._gpu_way.cache_clear()
    monkeypatch.setattr(sm.sys, "platform", platform)
    monkeypatch.setattr(sm, "run", lambda cmd, check: SimpleNamespace(stderr=f"  Stream #0:0: {stream}, 1920x1080"))
    cmd = sm._command("ffmpeg", "film.mkv", gpu=True)
    sm._gpu_way.cache_clear()
    assert cmd[cmd.index("-hwaccel") + 1] == way
    steps = cmd[cmd.index("-vf") + 1].split(",")
    assert steps[1:-2] == (["hwdownload", f"format={layout}"] if layout else [])       # after fps, before scale
    assert "-hwaccel" not in sm._command("ffmpeg", "film.mkv")


def test_working_in_parts_changes_nothing(monkeypatch):
    film = np.random.default_rng(4).integers(0, 255, (1500, 24, 32), np.uint8)
    dub = np.delete(film, slice(700, 800), axis=0)

    def result():
        v, d = sm.features(film), sm.features(dub)
        return v, sm.find_anchors(v, d)[0]
    whole = result()
    monkeypatch.setattr(sm, "_AT_ONCE", 170)
    monkeypatch.setattr(sm, "_PLACES_AT_ONCE", 3)
    parts = result()
    assert len(whole[1]) > 20
    assert all(np.allclose(a, b, atol=1e-4) for a, b in zip(whole, parts))


def test_stopping_does_not_wait_for_a_launchers_ffmpeg():
    """Chocolatey's ffmpeg.exe starts the real one: ending it leaves that running, with the error output open."""
    child = "import sys\nwhile True: sys.stdout.buffer.write(bytes(65536))"
    launcher = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}], stdout=1, stderr=2)"
    stopped_at = []

    def cancelled() -> bool:
        stopped_at.append(time.monotonic())
        return True

    with pytest.raises(FFmpegError):
        run_streaming([sys.executable, "-c", launcher], lambda data: None, cancelled)
    assert time.monotonic() - stopped_at[0] < 3


# ------------------------------------------------------------------ the window
@pytest.fixture
def window(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)      # not the user's
    w.dub_bar.switch.setChecked(False)
    monkeypatch.setattr(w, "_probe", lambda p: MediaInfo(p, duration=600, fps=29.97, has_audio=True, has_video=True))
    for quiet in ("_remember_dir", "_load_waveform", "_reload_preview", "_schedule_preview"):
        monkeypatch.setattr(w, quiet, lambda *a, **k: None)         # no files, no user settings
    w._autosave.timeout.disconnect()
    w.set_video("v")
    w.set_dub("d")
    yield w
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


MATCH = sm.SceneMatch(PAL, 3110.3, [sm.Difference(328.9, 313.9, -14.98), sm.Difference(400, 397, 1.0)],
                      [sm.Line(10, 80, 1.0, -5.0)], 0.99)


@pytest.mark.parametrize("seconds, shown", [(3725.5, "1:02:05.5"), (299.97, "5:00.0")])
def test_results_show_the_time(seconds, shown):
    m = sm.SceneMatch(1.0, 0.0, [sm.Difference(seconds, 200, 7)])
    assert result_lines(m)[0][1].startswith(shown)


def test_applying_is_one_undo_step(window):
    before = window.sync_settings()
    window.scene_box._finish(MATCH, "")
    assert window.scene_box.list.count() == len(result_lines(MATCH)) == 3
    window.scene_box.apply_btn.click()
    s = window.sync_settings()
    assert s.offset_ms == 3110.3 and s.cuts == MATCH.cuts()
    assert sync_engine.build_plan(s).tempo == pytest.approx(PAL)
    assert len(window._cut_rows) == 2 and window.isWindowModified()
    window.undo()
    assert window.sync_settings() == before


def ticks(box) -> list[Qt.CheckState]:
    return [box.list.item(i).checkState() for i in range(box.list.count())]


ON, OFF = Qt.CheckState.Checked, Qt.CheckState.Unchecked


def test_only_the_ticked_scenes_are_cut(window):
    box = window.scene_box
    box._finish(MATCH, "")
    assert box.all.checkState() == ON and box.note.isHidden()
    box.list.item(1).setCheckState(OFF)                     # row 0 is the part with another speed: not a cut
    assert box.all.checkState() == Qt.CheckState.PartiallyChecked and not box.note.isHidden()
    box.refresh()                                           # another language: the choice stays
    assert ticks(box)[1:] == [OFF, ON]
    box.apply_btn.click()
    s = window.sync_settings()
    assert s.cuts == [{"src": 397, "gap_ms": 1000.0}]
    assert s.offset_ms == 3110.3 and sync_engine.build_plan(s).tempo == pytest.approx(PAL)
    box._finish(MATCH, "")                                  # the next comparison starts with all of them
    assert ticks(box)[1:] == [ON, ON]


def test_all_or_none(window):
    box = window.scene_box
    box._finish(MATCH, "")
    box.all.click()
    assert ticks(box)[1:] == [OFF, OFF] and box.all.checkState() == OFF
    box.list.item(2).setCheckState(ON)
    box.all.click()                                         # some: a click ticks the rest
    assert ticks(box)[1:] == [ON, ON] and box.all.checkState() == ON
    box.all.click()
    box.apply_btn.click()
    assert window.sync_settings().cuts == [] and window.sync_settings().offset_ms == 3110.3


def test_the_result_says_only_what_changes():
    assert summary(sm.SceneMatch(1.0, 4004, [])) == "Offset +4.00 s"
    assert summary(sm.SceneMatch(1.0, -0.4, [])) == "Offset +0.00 s"
    assert summary(MATCH) == "Offset +3.11 s · 2 cuts · Speed 95.9%"
    assert summary(sm.SceneMatch(0.9998, 0, [sm.Difference(400, 396, 300)])) == "Offset +0.00 s · 1 cut · Speed 99.98%"
    assert result_lines(sm.SceneMatch(1.0, 0, [sm.Difference(400.2, 396, 300)]))[0][1] == "6:40.2 · 5:00 missing from the dub"


def test_with_nothing_to_choose_the_box_closes_after_applying(window):
    box = window.scene_box
    box._finish(replace(MATCH, differences=[], other_speed=[]), "")
    box.apply_btn.click()
    assert box.match is None and window.sync_settings().offset_ms == 3110.3


def test_a_click_on_a_tick_box_only_ticks(window):
    box, shown = window.scene_box, []
    box.showRequested.disconnect()
    box.showRequested.connect(shown.append)
    box._finish(MATCH, "")
    box.list.setParent(None)
    box.list.resize(400, 170)
    box.list.show()
    row = box.list.visualItemRect(box.list.item(1))
    option = QStyleOptionViewItem()
    box.list.itemDelegate().initStyleOption(option, box.list.indexFromItem(box.list.item(1)))
    option.rect, option.widget = row, box.list
    tick = box.list.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, box.list)
    QTest.mouseClick(box.list.viewport(), Qt.MouseButton.LeftButton, pos=tick.center())
    assert ticks(box)[1] == OFF and not shown
    QTest.mouseClick(box.list.viewport(), Qt.MouseButton.LeftButton, pos=row.center())
    assert ticks(box)[1] == OFF and [h.video_s for h in shown] == [328.9]
    box.list.setCurrentRow(1)
    QTest.keyClick(box.list, Qt.Key.Key_Space)              # the keyboard ticks too
    assert ticks(box)[1] == ON and len(shown) == 1
    box.list.setParent(box)


def test_the_findings_stay_after_applying(window):
    box = window.scene_box
    box.setVisible(True)                                    # as while comparing
    box._finish(MATCH, "")
    box.list.item(2).setCheckState(OFF)
    box.apply_btn.click()
    assert [c["src"] for c in window.cuts] == [313.9]
    assert not box.isHidden() and ticks(box)[1:] == [ON, OFF] and box.close_btn.isHidden()
    window._cut_rows[0][1].setValue(-14000)                 # corrected by hand
    window._add_cut(500.0, 250)
    box.list.item(2).setCheckState(ON)
    box.apply_btn.click()                                   # one more scene: the rest stays as it is
    assert [(c["src"], c["gap_ms"]) for c in window.cuts] == [(313.9, -14000), (397, 1000), (500, 250)]
    box.list.item(1).setCheckState(OFF)
    box.apply_btn.click()
    assert [c["src"] for c in window.cuts] == [397, 500]
    window.undo()
    assert [c["src"] for c in window.cuts] == [313.9, 397, 500] and box.match is MATCH


def test_a_cut_made_by_hand_stays_with_any_speed(window):
    box = window.scene_box
    # the box of the speed has 5 decimals
    box._finish(sm.SceneMatch(1.0012345, 3110.3, MATCH.differences), "")
    box.apply_btn.click()
    window._add_cut(500.0, 250)
    box.list.item(1).setCheckState(OFF)
    box.apply_btn.click()
    assert [c["src"] for c in window.cuts] == [313.9, 500]


@pytest.mark.parametrize("change", ["offset", "speed", "undo"])
def test_applying_again_sets_the_speed_and_offset_again(window, change):
    box = window.scene_box
    box._finish(MATCH, "")
    box.apply_btn.click()
    if change == "offset":
        window.offset_spin.setValue(0)
    elif change == "speed":
        window.fps_enable.setChecked(False)
    else:
        window.undo()
    box.apply_btn.click()
    s = window.sync_settings()
    assert s.offset_ms == 3110.3 and s.cuts == MATCH.cuts()
    assert sync_engine.build_plan(s).tempo == pytest.approx(PAL)


def test_a_new_file_forgets_the_result(window):
    window.scene_box._finish(MATCH, "")
    window.set_dub("another")
    assert window.scene_box.match is None


def test_a_dub_without_pictures_is_explained(window, monkeypatch):
    errors = []
    monkeypatch.setattr(window, "_error", errors.append)
    monkeypatch.setattr(window, "_start_worker", lambda w: pytest.fail("nothing to compare"))
    window.dub_info.has_video = False
    window.tools = window.tools or object()
    window.compare_scenes()
    assert len(errors) == 1


def test_another_way_to_read_starts_a_running_comparison_again(window, monkeypatch):
    started = []
    monkeypatch.setattr(window, "_start_worker", started.append)
    window.tools = window.tools or SimpleNamespace(ffmpeg="ffmpeg")
    window._set_scene_reader("cpu")                     # nothing runs yet
    window.compare_scenes()
    window._set_scene_reader("cpu")                     # the same one
    assert [w._reader for w in started] == ["cpu"]
    window._set_scene_reader("gpu")
    assert [w._reader for w in started] == ["cpu", "gpu"] and started[0]._cancelled
    started[1].reader.emit("gpu")
    assert window.scene_box.label.text().endswith("GPU")
    window.scene_box.clear()
