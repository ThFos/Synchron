"""The cuts are part of the export's one command: nothing is written beforehand, and they are exactly where chosen."""
from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest

from synchron.core import codecs
from synchron.core.ffmpeg_utils import FFTools
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile, SyncSettings

RATE = 48000
SOUND = "aevalsrc=0.4*sin(2*PI*t*(200+30*t))|0.3*sin(2*PI*330*t):s=48000:d=8"
CUTS = [{"src": 0.0, "gap_ms": 0.0, "muted": True}, {"src": 2.0, "gap_ms": 0.0}, {"src": 4.0, "gap_ms": 500.0},
        {"src": 6.0, "gap_ms": -1000.0}]

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")


def sound(path) -> np.ndarray:
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.float32).reshape(-1, 2)


def export(folder, monkeypatch, dub: str, make: list[str], sync=SyncSettings(cuts=CUTS), **export):
    """The export of a dub made with the ffmpeg options ``make``, with no command besides the export's."""
    video, dub, out = folder / "v.mkv", folder / dub, folder / f"o.{export['container']}"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x36:r=25:d=8", str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", SOUND, *make, str(dub)], check=True)
    monkeypatch.setattr(Exporter, "_run", lambda *_: pytest.fail("a file was prepared"))
    Exporter(FFTools("ffmpeg", "ffprobe"), stretch_backend="ffmpeg").export(SyncProfile(
        video_path=str(video), audio_path=str(dub), sync=sync,
        export=ExportSettings(**export)), str(out))
    return dub, out


@pytest.mark.parametrize("dub, make", [("d.flac", []), ("d.wma", ["-c:a", "wmav2"])], ids=["flac", "wma"])
def test_the_parts_are_where_they_were_cut(tmp_path, monkeypatch, dub, make):
    """The first packet of a WMA is long, and the times in the file aren't those of the samples."""
    dub, out = export(tmp_path, monkeypatch, dub, make, container="mka", audio_codec="wavpack")
    whole, got = sound(dub), sound(out)
    wanted = np.concatenate([np.zeros((2 * RATE, 2)), whole[2 * RATE:4 * RATE], np.zeros((RATE // 2, 2)),
                             whole[4 * RATE:6 * RATE], whole[7 * RATE:]])
    assert got.shape == wanted.shape and np.abs(got - wanted).max() < 1e-3


def test_channels_without_names_are_named(tmp_path, monkeypatch):
    """FFmpeg would take the third one for the low sounds."""
    three = ["-af", "pan=3c|c0=c0|c1=c1|c2=c0", "-c:a", "pcm_s16le"]
    dub, out = export(tmp_path, monkeypatch, "d.mka", three, container="mkv", audio_codec="ac3")
    assert codecs.missing_layout(codecs.probe_audio(str(dub), "ffprobe")) == "3.0"
    assert codecs.probe_audio(str(out), "ffprobe")["layout"] == "3.0"


@pytest.mark.parametrize("tempo, offset", [(1.04, -500.0), (0.96, -500.0), (1.0, -500.0), (1.04, 500.0)])
def test_a_silent_first_part_with_speed_and_offset(tmp_path, monkeypatch, tempo, offset):
    _, out = export(tmp_path, monkeypatch, "d.flac", [], container="mka", audio_codec="wavpack", sync=SyncSettings(
        cuts=CUTS[:2], offset_ms=offset, enable_time_stretch=True, stretch_factor=tempo))
    begins = np.argmax(np.abs(sound(out)).max(axis=1) > 0.05) / RATE
    assert begins == pytest.approx(2.0 / tempo + offset / 1000, abs=0.03)
