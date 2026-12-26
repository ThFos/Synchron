""""auto" uses the graphics card that the computer has, whichever encoders FFmpeg knows."""
from __future__ import annotations

import pytest

from synchron.core import codecs, ffmpeg_utils
from synchron.core.ffmpeg_utils import HWACCEL_ENCODERS, FFmpegError, FFTools
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile


@pytest.mark.parametrize("chosen, present, tried, note", [
    ("auto", "nvenc", ["nvenc"], None), ("auto", "amf", ["nvenc", "qsv", "amf"], None),
    ("auto", "none", ["nvenc", "qsv", "amf", "none"], "h264_amf"), ("nvenc", "none", ["nvenc", "none"], "h264_nvenc"),
    ("none", "none", ["none"], None)])
def test_the_cards_are_tried_in_turn(monkeypatch, chosen, present, tried, note):
    asked = []

    def export(_exporter, profile, *_):
        asked.append(profile.export.hwaccel)
        if asked[-1] != present:
            raise FFmpegError(f"[{HWACCEL_ENCODERS[asked[-1]]}] Error while opening encoder")
        return "o.mkv"
    monkeypatch.setattr(codecs, "_export_audio", export)
    monkeypatch.setattr(ffmpeg_utils, "available_encoders", lambda _: {"nvenc", "qsv", "amf"})
    exporter = Exporter(FFTools("ffmpeg", "ffprobe"))
    codecs.export(exporter, SyncProfile(export=ExportSettings(transcode_video=True, hwaccel=chosen)), "o.mkv")
    assert asked == tried and exporter.last_notes.get("video_fallback") == note
