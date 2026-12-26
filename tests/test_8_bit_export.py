"""A video that is encoded again: 8 bit, so that it plays everywhere. HDR stays HDR, or gets the colours of a normal
screen."""
from __future__ import annotations

import json
import shutil
import subprocess

import numpy as np
import pytest

from synchron.core import codecs, ffmpeg_utils, video_processor
from synchron.core.ffmpeg_utils import FFTools, has_filter
from synchron.core.video_processor import Exporter, probe
from synchron.models import ExportSettings, SyncProfile

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
SCREEN = "master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50):max-cll=1000,400"


def exported(folder, curve: str, transcode: bool = True, to_sdr: bool = True, file: str = "o.mkv",
             names: bool = True, hwaccel: str = "none") -> dict:
    """The first picture of the export of a grey 10-bit film: 100 nits, if ``curve`` is smpte2084 (HDR10)."""
    video, dub, out = (str(folder / n) for n in ("v.mkv", "d.wav", file))
    make = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
    notes = f":transfer={curve}:{SCREEN}" + ":colorprim=bt2020:colormatrix=bt2020nc" * names if curve else ""
    subprocess.run([*make, "color=s=320x180:r=25:d=1,format=yuv420p10,geq=lum=509:cb=512:cr=512", "-c:v", "libx265",
                    "-x265-params", "log-level=error" + notes, video], check=True)
    subprocess.run([*make, "sine=d=1", dub], check=True)
    Exporter(FFTools("ffmpeg", "ffprobe")).export(
        SyncProfile(video_path=video, audio_path=dub,
                    export=ExportSettings(container=file[2:], transcode_video=transcode, hwaccel=hwaccel,
                                          hdr_to_sdr=to_sdr)), out)
    return json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+#1", "-show_frames", "-of", "json",
         out], check=True, capture_output=True).stdout)["frames"][0] | {"file": out}


def notes_for_hdr(frame: dict) -> list:
    return [n for n in frame.get("side_data_list", []) if "light" in n["side_data_type"].lower()
            or "mastering" in n["side_data_type"].lower()]


def test_a_10_bit_video_becomes_8_bit(tmp_path):
    assert exported(tmp_path, "")["pix_fmt"] == "yuv420p"


def test_an_odd_size_becomes_even(tmp_path):
    video, out = str(tmp_path / "v.mkv"), str(tmp_path / "o.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=65x37:r=25:d=1,format=yuv444p", "-f", "lavfi",
                    "-i", "sine=d=1", "-c:v", "ffv1", video], check=True)
    Exporter(FFTools("ffmpeg", "ffprobe")).export(
        SyncProfile(video_path=video, audio_path=video,
                    export=ExportSettings(container="mkv", transcode_video=True, hwaccel="none")), out)
    info = probe(FFTools("ffmpeg", "ffprobe"), out)
    assert (info.width, info.height) == (64, 36)


def test_an_hdr_video_gets_the_colours_of_a_normal_screen(tmp_path):
    if not has_filter("ffmpeg", "zscale"):
        pytest.skip("needs zscale")
    frame = exported(tmp_path, "smpte2084")
    assert (frame["pix_fmt"], frame["color_transfer"], frame["color_space"]) == ("yuv420p", "bt709", "bt709")
    assert not notes_for_hdr(frame)
    grey = subprocess.run(["ffmpeg", "-v", "error", "-i", frame["file"], "-frames:v", "1", "-vf", "format=rgb24", "-f",
                           "rawvideo", "-"], check=True, capture_output=True).stdout
    assert np.frombuffer(grey, np.uint8).mean() == pytest.approx(216, abs=3)        # as in the dub's picture


def test_a_copied_hdr_video_stays_as_it_is(tmp_path):
    frame = exported(tmp_path, "smpte2084", transcode=False)
    assert (frame["pix_fmt"], frame["color_transfer"]) == ("yuv420p10le", "smpte2084") and notes_for_hdr(frame)


@pytest.mark.parametrize("curve", ["smpte2084", "arib-std-b67"])
def test_an_hdr_video_stays_hdr(tmp_path, curve):
    frame = exported(tmp_path, curve, to_sdr=False, file="o.mp4")
    assert (frame["pix_fmt"], frame["color_transfer"], frame["color_space"], frame["color_primaries"]) == (
        "yuv420p10le", curve, "bt2020nc", "bt2020")
    video = codecs.probe_video(frame["file"], "ffprobe")
    assert (video["vcodec"], video["hdr"]) == ("hevc", True)


def test_a_video_that_names_only_the_curve_gets_the_other_names(tmp_path):
    frame = exported(tmp_path, "smpte2084", to_sdr=False, names=False)
    assert (frame["color_transfer"], frame["color_space"], frame["color_primaries"]) == (
        "smpte2084", "bt2020nc", "bt2020")


def test_a_card_that_cannot_make_hevc_leaves_it_to_the_processor(tmp_path, monkeypatch):
    monkeypatch.setitem(ffmpeg_utils.HWACCEL_ENCODERS, "nvenc", "h264_missing")
    monkeypatch.setattr(ffmpeg_utils, "available_encoders", lambda _: {"nvenc"})
    frame = exported(tmp_path, "smpte2084", to_sdr=False, hwaccel="auto")
    assert (frame["pix_fmt"], frame["color_transfer"]) == ("yuv420p10le", "smpte2084")


def test_an_ffmpeg_without_zscale_still_exports(tmp_path, monkeypatch):
    monkeypatch.setattr(video_processor, "has_filter", lambda *_: False)
    assert exported(tmp_path, "smpte2084")["pix_fmt"] == "yuv420p"
