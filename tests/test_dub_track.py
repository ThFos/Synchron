"""The dub from a video with several audio tracks: the chosen one is seen, heard and exported."""
from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from synchron.config import load_config
from synchron.core import codecs as C
from synchron.core.audio_processor import decode_mono
from synchron.core.ffmpeg_utils import FFTools
from synchron.core.video_processor import Exporter
from synchron.gui.player_widget import PreviewPlayer
from synchron.models import ExportSettings, MediaInfo, SyncProfile, SyncSettings
from synchron.persistence import project_store as ps
from synchron.ui.cuts import make_preview
from synchron.ui.window import MainWindow

FFMPEG, FFPROBE = shutil.which("ffmpeg"), shutil.which("ffprobe")
TRACKS = [{"codec": "ac3", "channels": 2, "title": "", "language": "eng", "default": False},
          {"codec": "ac3", "channels": 6, "title": "Studio dub", "language": "ell", "default": False}]


@pytest.mark.parametrize("language, expected", [("gre", 1), ("eng", 0), ("fre", 0), ("und", 0)])
def test_the_track_in_the_dubs_language_is_taken_first(language, expected):
    assert C.dub_track(TRACKS, language) == expected
    assert C.dub_track([], language) == 0


def test_projects_remember_the_track_and_older_ones_use_the_first():
    assert SyncProfile.from_dict(SyncProfile(audio_track=2).to_dict()).audio_track == 2
    assert SyncProfile.from_dict({"audio_path": "dub.mkv"}).audio_track == 0


# ------------------------------------------------------------------ with real files
def hz(samples: np.ndarray) -> int:
    """The tone of the third second."""
    return round(int(np.argmax(np.abs(np.fft.rfft(samples[16000:24000])))), -1)


@pytest.fixture(scope="module")
def films(tmp_path_factory):
    """(a video, a dub with 500 Hz as track 1 and 1500 Hz in 5.1, 1 s late, as track 2)."""
    if not (FFMPEG and FFPROBE):
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("films")
    video, dub = str(folder / "v.mkv"), str(folder / "dub.mkv")
    ff = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=6"]
    subprocess.run([*ff, "-f", "lavfi", "-i", "sine=f=200:d=6", "-c:v", "mpeg4", "-c:a", "ac3", video], check=True)
    subprocess.run([*ff, "-f", "lavfi", "-i", "sine=f=500:d=6", "-itsoffset", "1", "-f", "lavfi", "-i",
                    "sine=f=1500:d=5", "-map", "0", "-map", "1", "-map", "2", "-c:v", "mpeg4", "-c:a", "ac3",
                    "-ac:a:0", "2", "-ac:a:1", "6", "-metadata:s:a:0", "language=eng",
                    "-metadata:s:a:1", "language=gre", dub], check=True)
    return video, dub


@pytest.mark.parametrize("track, tone, channels", [(0, 500, 2), (1, 1500, 6)])
@pytest.mark.parametrize("sync", [
    SyncSettings(), SyncSettings(offset_ms=200), SyncSettings(offset_ms=-200),
    SyncSettings(enable_time_stretch=True, stretch_factor=1.01),
    SyncSettings(enable_time_stretch=True, stretch_factor=1.01, preserve_pitch=False),
    SyncSettings(cuts=[{"src": 1.0, "gap_ms": 300.0}])], ids=["copy", "later", "earlier", "speed", "pitch", "cut"])
def test_the_export_has_the_chosen_track(films, tmp_path, track, tone, channels, sync):
    video, dub = films
    out = str(tmp_path / "o.mkv")
    Exporter(FFTools(FFMPEG, FFPROBE), stretch_backend="ffmpeg").export(SyncProfile(
        video_path=video, audio_path=dub, audio_track=track, sync=sync,
        export=ExportSettings(container="mkv", audio_codec="auto")), out)
    assert hz(decode_mono(FFMPEG, out)) == pytest.approx(tone, abs=20)
    assert C.probe_audio(out, FFPROBE)["channels"] == channels


def test_waveform_and_preview_use_the_chosen_track(films, tmp_path):
    for track, tone in ((0, 500), (1, 1500)):
        assert hz(decode_mono(FFMPEG, films[1], track=track)) == tone
        out = make_preview(FFMPEG, films[1], [{"src": 1.0, "gap_ms": 300.0}], 1.0, str(tmp_path / "p.wav"), track=track)
        assert hz(decode_mono(FFMPEG, out)) == tone


# ------------------------------------------------------------------ the window
@pytest.fixture
def window(monkeypatch):
    QApplication.instance() or QApplication([])
    w = MainWindow(load_config())
    monkeypatch.setattr(w, "_probe", lambda p: MediaInfo(p, duration=6000, fps=25, has_audio=True))
    monkeypatch.setattr(w, "_locate", lambda p: p)
    monkeypatch.setattr(C, "probe_video", lambda path, ffprobe: {
        "vcodec": "h264", "subs": [], "audio": TRACKS if "many" in path else TRACKS[:1]})
    monkeypatch.setattr(C, "probe_audio", lambda path, ffprobe, track=0: {
        "codec": "ac3", "profile": "", "bitrate": 384000, "channels": TRACKS[track]["channels"], "layout": "5.1",
        "rate": 48000, "delay": 0.0})
    w.loaded = []
    monkeypatch.setattr(w, "_load_waveform", lambda path, video: w.loaded.append((path, w.profile.audio_track)))
    for quiet in ("_remember_dir", "_reload_preview", "_schedule_preview", "_save_session", "_add_recent"):
        monkeypatch.setattr(w, quiet, lambda *a, **k: None)         # no files, no user settings
    w._autosave.timeout.disconnect()
    w._export.dub_language = "gre"
    yield w
    w.deleteLater()     # not close(): closeEvent saves to the user's real settings


def test_the_list_is_only_for_files_with_several_tracks(window):
    box = window.dub_card.track
    window.set_dub("one.mp4")
    assert box.isHidden() and window.profile.audio_track == 0
    window.set_dub("many.mkv")
    assert not box.isHidden() and box.currentIndex() == window.profile.audio_track == 1
    assert box.itemText(1).startswith("2 · ") and box.itemText(1).endswith("AC3 · 5.1 · Studio dub")


def test_another_track_is_loaded_when_chosen(window):
    window.set_dub("many.mkv")
    window.dub_card.track.activated.emit(1)         # the same one: nothing to do
    assert window.loaded == [("many.mkv", 1)]
    window.dub_card.track.activated.emit(0)
    assert window.loaded[1:] == [("many.mkv", 0)] and window.dub_detail["channels"] == 2


def test_a_project_opens_with_its_track(window, tmp_path):
    window.set_dub("many.mkv", track=0)             # not the one that would be chosen
    path = str(tmp_path / "p.synchronproj")
    ps.save_profile(window.collect_profile(), path)
    window.set_dub("many.mkv")
    assert window.open_project(path, ask=False) and window.profile.audio_track == 0


def test_the_player_changes_track_without_loading_the_file_again(monkeypatch):
    """Qt doesn't reload the file it already has, so it doesn't announce its tracks again either."""
    QApplication.instance() or QApplication([])
    p = PreviewPlayer()
    chosen = []
    monkeypatch.setattr(p._audio, "audioTracks", lambda: [1, 2])
    monkeypatch.setattr(p._audio, "setActiveAudioTrack", chosen.append)
    p.load("", "", 1)
    p.load("", "", 0)
    p.swap_audio("", 1)
    assert chosen == [1, 0, 1]
    p.load("", "", 5)                               # not in the file: left as it is
    assert chosen == [1, 0, 1]
    p.deleteLater()
