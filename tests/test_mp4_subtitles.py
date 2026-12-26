"""The subtitles of an MP4 are kept in an MKV."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from synchron.core.ffmpeg_utils import FFTools
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_they_become_srt(tmp_path):
    video, dub, srt, out = (str(tmp_path / n) for n in ("v.mp4", "d.wav", "s.srt", "o.mkv"))
    line = "00:00:00,200 --> 00:00:00,800\nΚαλημέρα"
    (tmp_path / "s.srt").write_text(f"1\n{line}\n", encoding="utf-8")
    make = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run([*make, "testsrc=s=64x36:r=25:d=1", "-i", srt, "-map", "0", "-map", "1", "-c:s", "mov_text",
                    video], check=True)
    subprocess.run([*make, "sine=d=1", dub], check=True)
    Exporter(FFTools("ffmpeg", "ffprobe")).export(
        SyncProfile(video_path=video, audio_path=dub, export=ExportSettings(
            container="mkv", audio_codec="auto")), out)
    kept = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-map", "0:s", "-c", "copy", "-f", "srt", "-"],
                          check=True, capture_output=True).stdout.decode()
    assert line in kept.replace("\r", "")
