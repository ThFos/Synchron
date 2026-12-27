"""The uncompressed sound of a Blu-ray: MKV can't hold it as it is, so it becomes FLAC."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from synchron.core import codecs, convert
from synchron.core.ffmpeg_utils import FFTools
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile


def sound_of(path) -> list[str]:
    """The codec of each audio track, and who encoded it."""
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                           "stream=codec_name:stream_tags=encoder", "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True, check=True).stdout.split()


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_the_original_is_kept(tmp_path):
    video, dub, out, converted = (str(tmp_path / n) for n in ("v.m2ts", "d.flac", "o.mkv", "c.mkv"))
    make = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run([*make, "testsrc=s=64x36:r=25:d=1", "-f", "lavfi", "-i", "sine=d=1:r=48000", "-ac", "2",
                    "-c:v", "mpeg2video", "-c:a", "pcm_bluray", video], check=True)
    subprocess.run([*make, "sine=d=1", dub], check=True)
    Exporter(FFTools("ffmpeg", "ffprobe")).export(SyncProfile(video_path=video, audio_path=dub, export=ExportSettings(
        container="mkv", audio_codec="ac3", copy_offset_only=False, keep_original_audio=True)), out)
    assert sound_of(out) == ["ac3,Synchron", "flac,Synchron"]
    m = convert.probe(video, "ffprobe")
    subprocess.run(convert.command("ffmpeg", m, convert.ConvertSettings("ac3", keep_original=True), converted),
                   check=True, capture_output=True)
    assert sound_of(converted) == ["ac3,Synchron", "flac,Synchron"]


def test_as_the_dub_it_is_encoded():
    assert not codecs.can_copy({"codec": "pcm_bluray"}, "mkv") and codecs.can_copy({"codec": "pcm_s24le"}, "mkv")
    assert codecs._dub_codec("pcm_bluray") == "pcm24"
