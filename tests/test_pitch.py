"""'Preserve voice pitch' off: the speed change resamples, so the pitch follows the speed."""
from __future__ import annotations

import pytest

from synchron.core import codecs as C
from synchron.core import sync_engine
from synchron.core.ffmpeg_utils import FFTools
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile, SyncSettings
from synchron.ui.cuts import CutPreviewWorker, needs_preview_file, preview_plan

PAL = dict(enable_fps_conversion=True, audio_fps=25.0, video_fps=23.976)


def test_speed_filters_keep_or_change_pitch():
    assert sync_engine.speed_filters(0.96, True, 48000)[0].startswith("atempo=")
    assert sync_engine.speed_filters(0.95904, False, 48000) == ["asetrate=46034", "aresample=48000"]
    # sample rate unknown: keep the pitch rather than guess
    assert sync_engine.speed_filters(0.96, False, 0)[0].startswith("atempo=")


def test_audio_filter_without_pitch_resamples():
    plan = sync_engine.build_plan(SyncSettings(offset_ms=200, preserve_pitch=False, **PAL))
    f = sync_engine.audio_filter(plan, apply_tempo=True, sample_rate=44100)
    times = sync_engine.FIRST_SAMPLE
    assert f == (f"[1:a]{times},asetrate={round(44100 * 23.976 / 25)},aresample=44100,"
                 f"adelay=200:all=1,{times}[a]")
    assert "atempo" not in f
    # pitch kept: unchanged
    plan = sync_engine.build_plan(SyncSettings(offset_ms=200, **PAL))
    assert "atempo=" in sync_engine.audio_filter(plan, apply_tempo=True, sample_rate=44100)


def test_export_command_uses_the_dub_sample_rate(monkeypatch):
    monkeypatch.setattr(C, "probe_audio", lambda path, ffprobe, track=0: {"rate": 48000})
    ex = Exporter(FFTools("ffmpeg", "ffprobe"), stretch_backend="ffmpeg")
    prof = SyncProfile(video_path="v.mp4", audio_path="d.ac3",
                       sync=SyncSettings(preserve_pitch=False, **PAL), export=ExportSettings(container="mkv"))
    cmd = ex._build_base_command(prof, "o.mkv", None, audio=C.AudioOut(copy=False, encoder="eac3"))
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "asetrate=46034,aresample=48000" in fc and "atempo" not in fc


@pytest.mark.parametrize("cuts,tempo,player_ok,expected", [
    ([], 1.0, False, False),
    ([], 0.96, True, False),        # the player plays the speed itself (compensation, or pitch may change)
    ([], 0.96, False, True),        # pitch must be kept and the player can't: render the file
    ([{"src": 5.0, "gap_ms": 300}], 1.0, True, True),
])
def test_needs_preview_file(cuts, tempo, player_ok, expected):
    assert needs_preview_file(cuts, tempo, player_ok) is expected


CUT = [{"src": 5.0, "gap_ms": 300}]


@pytest.mark.parametrize("cuts,tempo,keep,player_ok,render,bake", [
    ([], 1.0, True, False, False, False),     # nothing to do: the player plays the dub
    ([], 0.96, True, True, False, False),     # the player keeps the pitch itself (compensation)
    ([], 0.96, True, False, True, True),      # pitch kept, the player can't: the speed goes into the file
    ([], 0.96, False, True, False, False),    # pitch changes: the player plays the speed itself
    (CUT, 0.96, True, True, True, True),      # cuts + pitch kept: speed in the file (atempo)
    (CUT, 0.96, False, True, True, False),    # cuts + pitch changes: only the cuts in the file
    (CUT, 1.0, False, True, True, False),
])
def test_preview_plan(cuts, tempo, keep, player_ok, render, bake):
    pv = preview_plan(cuts, tempo, keep, player_ok)
    assert (pv.render, pv.bake_speed) == (render, bake)


def test_preview_worker_reports_the_speed_inside_the_file():
    # the player plays plan tempo / this, so a file without the speed must report 1.0
    assert CutPreviewWorker("ffmpeg", "d.wav", CUT, 0.96, "p.wav", 1, bake_speed=True).baked_tempo == 0.96
    assert CutPreviewWorker("ffmpeg", "d.wav", CUT, 0.96, "p.wav", 1, bake_speed=False).baked_tempo == 1.0
