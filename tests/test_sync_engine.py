"""Unit tests for the pure synchronization math (no Qt/FFmpeg needed)."""
from __future__ import annotations

import math
import shutil
import subprocess

import pytest

from synchron.core import sync_engine
from synchron.core.ffmpeg_utils import atempo_chain
from synchron.models import SyncSettings


def test_frames_ms_roundtrip() -> None:
    assert sync_engine.frames_to_ms(24, 24) == pytest.approx(1000.0)
    assert sync_engine.ms_to_frames(1000, 24) == pytest.approx(24.0)


def test_fps_tempo_pal_slowdown() -> None:
    # PAL 25fps dub onto 24fps film -> slow down to ~0.96x
    assert sync_engine.fps_tempo(25.0, 24.0) == pytest.approx(0.96)


def test_fps_tempo_invalid() -> None:
    with pytest.raises(ValueError):
        sync_engine.fps_tempo(0, 24)


def test_build_plan_combines_fps_and_stretch() -> None:
    s = SyncSettings(enable_fps_conversion=True, audio_fps=25, video_fps=24,
                     enable_time_stretch=True, stretch_factor=1.01, offset_ms=120)
    plan = sync_engine.build_plan(s)
    assert plan.tempo == pytest.approx(0.96 * 1.01)
    assert plan.offset_ms == 120
    assert plan.needs_stretch and plan.needs_offset


def test_positive_offset_uses_adelay() -> None:
    plan = sync_engine.build_plan(SyncSettings(offset_ms=250))
    f = sync_engine.audio_filter(plan, apply_tempo=True)
    assert "adelay=250:all=1" in f


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_silence_before_a_slower_dub_has_times(tmp_path) -> None:
    plan = sync_engine.build_plan(SyncSettings(offset_ms=2000, enable_time_stretch=True, stretch_factor=0.96))
    out = str(tmp_path / "out.mka")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=5", "-filter_complex",
                    sync_engine.audio_filter(plan, apply_tempo=True, input_label="0:a"), "-map", "[a]", "-c:a", "ac3",
                    out], check=True)
    times = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "packet=pts_time", "-of", "csv=p=0", out],
                           capture_output=True, text=True, check=True).stdout.replace(",", "").split()
    steps = [float(b) - float(a) for a, b in zip(times, times[1:])]
    assert len(steps) > 150 and max(steps) < 0.05 and min(steps) > 0.02


def test_negative_offset_uses_atrim() -> None:
    plan = sync_engine.build_plan(SyncSettings(offset_ms=-500))
    f = sync_engine.audio_filter(plan, apply_tempo=True)
    assert "atrim=start=0.500000" in f and "asetpts" in f


def test_without_settings_the_dub_only_starts_at_its_first_sample() -> None:
    f = sync_engine.audio_filter(sync_engine.build_plan(SyncSettings()), apply_tempo=True)
    assert f == f"[1:a]{sync_engine.FIRST_SAMPLE}[a]"


def test_the_cuts_come_before_the_speed_and_the_offset() -> None:
    plan = sync_engine.build_plan(SyncSettings(enable_time_stretch=True, stretch_factor=1.5, offset_ms=250))
    f = sync_engine.audio_filter(plan, apply_tempo=True, cuts=[{"src": 4, "gap_ms": 500}], layout="5.1")
    steps = [sync_engine.FIRST_SAMPLE, "channelmap=channel_layout=5.1", "asplit", "concat", "atempo", "adelay=250"]
    assert [f.index(s) for s in steps] == sorted(f.index(s) for s in steps)
    unchanged = [{"src": 4, "gap_ms": 0}]
    assert "concat" not in sync_engine.audio_filter(plan, apply_tempo=True, cuts=unchanged)


def test_apply_tempo_false_skips_stretch() -> None:
    plan = sync_engine.build_plan(SyncSettings(enable_time_stretch=True, stretch_factor=1.5))
    f = sync_engine.audio_filter(plan, apply_tempo=False)
    assert "atempo" not in f


@pytest.mark.parametrize("tempo", [0.96, 0.3, 3.0, 5.0, 0.1])
def test_atempo_chain_product_matches(tempo: float) -> None:
    factors = [float(x.split("=")[1]) for x in atempo_chain(tempo)]
    assert all(0.5 <= f <= 2.0 + 1e-9 for f in factors)
    assert math.prod(factors) == pytest.approx(tempo)
