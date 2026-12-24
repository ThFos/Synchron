"""The video's audio track that the dub is compared with: chosen in the list, seen, heard and saved."""
from __future__ import annotations

import pytest
from test_dub_track import TRACKS, window  # noqa: F401

from synchron.core import codecs as C
from synchron.gui.player_widget import PreviewPlayer
from synchron.persistence import project_store as ps


@pytest.mark.parametrize("default, expected", [(None, 1), (0, 0), (1, 1)])
def test_at_first_it_is_the_one_ffmpeg_takes(default, expected):
    assert C.main_track([t | {"default": i == default} for i, t in enumerate(TRACKS)]) == expected
    assert C.main_track([]) == 0


def test_another_track_is_loaded_and_saved(window, tmp_path, monkeypatch):  # noqa: F811
    loaded, heard, box = [], [], window.video_card.track
    monkeypatch.setattr(window, "_load_waveform", lambda path, video: loaded.append(window.profile.video_audio_track))
    monkeypatch.setattr(window.player, "set_video_track", heard.append)
    window.set_video("one.mp4")
    assert box.isHidden()
    window.set_video("many.mkv")
    assert not box.isHidden() and box.currentIndex() == 1
    window.offset_spin.setValue(250)
    box.activated.emit(1)                           # the same one: nothing to do
    box.activated.emit(0)
    assert loaded == heard == [0, 1, 0] and window.offset_spin.value() == 250
    path = str(tmp_path / "p.synchronproj")
    ps.save_profile(window.collect_profile(), path)
    window.set_video("many.mkv")
    assert window.open_project(path, ask=False) and window.profile.video_audio_track == 0


def test_the_player_plays_the_chosen_track(window, monkeypatch):  # noqa: F811
    p, chosen = PreviewPlayer(), []
    monkeypatch.setattr(p._video, "audioTracks", lambda: [1, 2])
    monkeypatch.setattr(p._video, "setActiveAudioTrack", chosen.append)
    p.set_video_track(1)
    p._video.tracksChanged.emit()                   # the file is ready only now
    p.set_video_track(5)                            # not in the file: left as it is
    assert chosen == [1, 1]
    p.deleteLater()
