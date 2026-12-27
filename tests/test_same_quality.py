"""Changing the codec keeps the quality: an empty bitrate is worked out from the dub (AAC 256k -> AC3 448k)."""
from __future__ import annotations

import pytest

from synchron.core import codecs as C
from synchron.core import sync_engine
from synchron.models import ExportSettings, SyncSettings


def info(codec, kbit=None, channels=2, profile=""):
    return {"codec": codec, "profile": profile, "bitrate": kbit and kbit * 1000, "channels": channels,
            "layout": "", "rate": 48000}


@pytest.mark.parametrize("src,target,expected", [
    (info("aac", 256), "ac3", "448k"),
    (info("aac", 256), "eac3", "320k"),
    (info("aac", 256), "aac-forced", "320k"),          # FFmpeg's AAC needs more than CoreAudio's
    (info("dts", 1509), "aac-forced", "576k"),         # AAC has no room for more in stereo
    (info("aac", 256), "opus", "192k"),
    (info("ac3", 640, 6), "eac3", "512k"),
    (info("aac", 768, 8), "ac3", "640k"),              # 7.1 -> 5.1, and AC3 stops at 640k
    (info("dts", 4000, 6, "DTS-HD MA"), "eac3", "768k"),   # lossless source: generous
    (info("aac", 256), "flac", None),
])
def test_same_quality(src, target, expected):
    assert C.same_quality(src, C.BY_KEY[target]) == expected


@pytest.mark.parametrize("typed,expected", [("", "448k"), ("384k", "384k")])
def test_export_bitrate_empty_means_same_quality(monkeypatch, typed, expected):
    monkeypatch.setattr(C, "probe_audio", lambda path, ffprobe, track=0: info("aac", 256))
    plan = sync_engine.build_plan(SyncSettings(enable_fps_conversion=True, audio_fps=25.0, video_fps=23.976))
    d = C.audio_decision("d.m4a", ExportSettings(container="mkv", audio_codec="ac3", audio_bitrate=typed), plan,
                         False, "ffprobe")
    assert d.bitrate == expected


@pytest.mark.parametrize("kbit,typed,expected", [
    (None, "128k", "128k"), (None, "", "256k"),     # the dub's bitrate is unknown: the typed one, else a generous one
    (192, "128k", "192k")])
def test_auto_codec_uses_the_typed_bitrate_when_the_dubs_is_unknown(monkeypatch, kbit, typed, expected):
    monkeypatch.setattr(C, "probe_audio", lambda path, ffprobe, track=0: info("mp3", kbit))
    plan = sync_engine.build_plan(SyncSettings(enable_fps_conversion=True, audio_fps=25.0, video_fps=23.976))
    d = C.audio_decision("d.mka", ExportSettings(container="mkv", audio_codec="auto", audio_bitrate=typed), plan,
                         False, "ffprobe")
    assert (d.codec.key, d.bitrate) == ("mp3", expected)
