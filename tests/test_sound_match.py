"""Comparing the sound of the video and the dub: speed, offset and cuts from the music and the effects."""
from __future__ import annotations

import os
import shutil
import wave
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.core import sound_match as sm
from synchron.models import MediaInfo
from synchron.ui.scenes import AutoMatchWorker, SoundMatchWorker
from synchron.ui.window import MainWindow

PAL = 23.976 / 25


def sound(seconds: float, seed: int) -> np.ndarray:
    """Short notes and noises at irregular moments."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(seconds * sm.RATE), np.float32)
    for at in np.cumsum(rng.uniform(0.1, 0.6, int(seconds * 3))):
        t = np.arange(int(rng.uniform(0.1, 0.8) * sm.RATE)) / sm.RATE
        note = np.sin(2 * np.pi * rng.uniform(100, 3000) * t) + rng.uniform(0, 0.5) * rng.normal(size=len(t))
        i = int(at * sm.RATE)
        part = out[i:i + len(t)]
        part += (rng.uniform(500, 3000) * note * np.exp(-6 * t))[:len(part)]
    return out


def compare(video: np.ndarray, dub: np.ndarray) -> sm.SceneMatch:
    return sm.match_levels(sm.levels(video), sm.levels(dub))


def cut(x: np.ndarray, a: float, b: float) -> np.ndarray:
    return x[int(a * sm.RATE):int(b * sm.RATE)]


@pytest.fixture(scope="module")
def two_languages() -> tuple[np.ndarray, np.ndarray]:
    """The same music with other voices."""
    music = sound(300, 1)
    return music + 0.7 * sound(300, 2), music + 0.7 * sound(300, 3)


@pytest.mark.parametrize("speed", [1, 1 / PAL, 1.0008 / PAL])
def test_speed_offset_and_a_small_cut(two_languages, speed):
    video, dub = two_languages
    dub = np.concatenate([cut(dub, 2, 150), cut(dub, 150.12, 300)])
    dub = np.interp(np.arange(0, len(dub) - 1, speed), np.arange(len(dub)), dub)
    m = compare(video, dub)
    assert m.tempo == pytest.approx(1 / speed, abs=1e-5)
    assert m.offset_ms == pytest.approx(2000, abs=10)
    assert [d.gap_s for d in m.differences] == pytest.approx([0.12], abs=0.01)
    assert m.differences[0].video_s == pytest.approx(150, abs=3)


def test_a_cut_in_the_middle_of_a_short_film_does_not_change_the_speed():
    music = sound(200, 1)
    video, dub = music + 1.2 * sound(200, 2), music + 1.2 * sound(200, 3)       # voices louder than the music
    m = compare(video, np.concatenate([cut(dub, 0, 100), cut(dub, 106, 200)]))
    assert m.tempo == 1 and m.offset_ms == pytest.approx(0, abs=10)
    assert [d.gap_s for d in m.differences] == pytest.approx([6], abs=0.01)


def test_a_part_that_only_the_dub_has(two_languages):
    video, dub = two_languages
    m = compare(video, np.concatenate([cut(dub, 0, 120), sound(20, 9), cut(dub, 120, 300)]))
    assert [(d.video_s, d.gap_s) for d in m.differences] == [pytest.approx((120, -20), abs=2)]
    assert m.differences[0].gap_s == pytest.approx(-20, abs=0.01)


def test_loud_voices_do_not_hide_the_part_before_a_cut():
    music = sound(300, 1)
    video, dub = music + 1.5 * sound(300, 2), music + 1.5 * sound(300, 3)
    m = compare(video, np.concatenate([cut(dub, 0, 40), cut(dub, 44, 300)]))
    assert m.tempo == 1 and m.offset_ms == pytest.approx(0, abs=10)
    assert [(d.video_s, d.gap_s) for d in m.differences] == [pytest.approx((40, 4), abs=1)]


def test_another_episode_with_the_same_titles_is_refused():
    titles, end, short = sound(60, 1), sound(50, 2), sound(12, 3)
    episodes = []
    for seed in (4, 5):
        x = sound(1200, seed)
        for at, same in ((0, titles), (300, short), (500, short), (900, short), (1150, end)):
            x[at * sm.RATE:at * sm.RATE + len(same)] = same
        episodes.append(x)
    with pytest.raises(sm.NoMatch):
        compare(*episodes)


def test_a_cut_does_not_split_a_sound_that_fades_in_the_silence_of_the_video(two_languages):
    noise = np.random.default_rng(4).normal(size=4 * sm.RATE).astype(np.float32)
    t = np.arange(len(noise)) / sm.RATE
    fading = noise * (5 + 1500 * np.exp(-9 * t) + 45 * np.exp(-2.2 * t) + 900 * (t > 1.4))      # then a voice
    video, dub = (np.concatenate([cut(x, 0, 150), quiet, cut(x, 150, 300)])
                  for x, quiet in zip(two_languages, (3 * noise[::-1], fading[:int(3.65 * sm.RATE)])))
    d, = compare(video, dub).differences
    assert d.gap_s == pytest.approx(0.35, abs=0.01) and 151.2 < d.dub_s < 151.4


def test_a_cut_where_neither_side_fits_gets_a_place():
    changes = np.random.default_rng(6).normal(size=(60 * sm.HZ, sm.BANDS))
    a, b = sm.Line(0, 28, 1.0, 0.0), sm.Line(32, 60, 1.0, 0.0)
    d = sm._find_cut(changes, -changes, np.ones(len(changes)), a, b)
    assert 20 <= d.video_s <= 40 and d.gap_s == pytest.approx(0)


@pytest.mark.parametrize("dub", [sound(300, 5), np.zeros(300 * sm.RATE, np.float32), np.zeros(0, np.float32)])
def test_another_sound_is_refused(two_languages, dub):
    with pytest.raises(sm.NoMatch):
        compare(two_languages[0], dub)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_real_files(two_languages, tmp_path):
    paths = [str(tmp_path / name) for name in ("v.wav", "d.wav")]
    for path, x in zip(paths, (two_languages[0], cut(two_languages[1], 3, 300))):
        with wave.open(path, "wb") as f:
            f.setparams((1, 2, sm.RATE, 0, "NONE", ""))
            f.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
    seen = []
    m = sm.compare_sound("ffmpeg", *paths, 300, 297, 0, 0, on_progress=seen.append)
    assert m.offset_ms == pytest.approx(3000, abs=10) and not m.differences
    assert seen == sorted(seen) and 0.95 < seen[-1] <= 1


# ------------------------------------------------------------------ the window
@pytest.fixture
def window(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)      # not the user's
    w.dub_bar.switch.setChecked(False)
    monkeypatch.setattr(w, "_probe", lambda p: MediaInfo(p, duration=600, fps=25, has_audio=True, has_video=p == "v"))
    for quiet in ("_remember_dir", "_load_waveform", "_reload_preview", "_schedule_preview"):
        monkeypatch.setattr(w, quiet, lambda *a, **k: None)         # no files, no user settings
    w._autosave.timeout.disconnect()
    w.tools = w.tools or SimpleNamespace(ffmpeg="ffmpeg", ffprobe="ffprobe")
    w.set_video("v")
    w.set_dub("d")
    yield w
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


def test_a_dub_without_pictures_can_be_compared(window, monkeypatch):
    started = []
    monkeypatch.setattr(window, "_start_worker", started.append)
    window.compare_sound()
    assert [type(w) for w in started] == [SoundMatchWorker]
    assert not window.sound_btn.isEnabled() and not window.scenes_btn.isEnabled()
    window.scene_box.clear()
    assert window.sound_btn.isEnabled() and window.scenes_btn.isEnabled()


def test_a_video_without_sound_is_explained(window, monkeypatch):
    errors = []
    monkeypatch.setattr(window, "_error", errors.append)
    monkeypatch.setattr(window, "_start_worker", lambda w: pytest.fail("nothing to compare"))
    window.video_info.has_audio = False
    window.compare_sound()
    assert len(errors) == 1


def test_another_way_to_read_pictures_does_not_stop_it(window, monkeypatch):
    started = []
    monkeypatch.setattr(window, "_start_worker", started.append)
    window.compare_sound()
    window._set_scene_reader("cpu")
    assert len(started) == 1 and window.scene_box.running()


def test_automatic_sync_uses_what_the_files_have(window, monkeypatch):
    started = []
    monkeypatch.setattr(window, "_start_worker", started.append)
    window.compare_auto()
    window.dub_info.has_video = True
    window._set_scene_reader("cpu")                         # no pictures are read yet, but they may be
    window.video_info.has_audio = False
    window.compare_auto()
    assert all(type(w) is AutoMatchWorker for w in started)
    assert [[p is not None for p in w._parts] for w in started] == [[True, False], [True, True], [False, True]]
    window.scene_box.clear()
    assert window.auto_btn.isEnabled() and started[-1]._parts[1]._cancelled


def test_the_result_says_how_much_each_was_used(window):
    window.scene_box._finish(sm.SceneMatch(1.0, 0.0, matched=0.9, by_scenes=0.08), "")
    assert "92%" in window.scene_box.label.text() and "8%" in window.scene_box.label.text()
