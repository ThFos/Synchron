"""A TS file whose sound and picture don't start together keeps them together, as an MKV does."""
from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest

from synchron.core import codecs, convert
from synchron.core.audio_processor import decode_samples
from synchron.core.ffmpeg_utils import FFTools
from synchron.core.scene_match import read_pictures
from synchron.core.video_processor import Exporter
from synchron.models import ExportSettings, SyncProfile, SyncSettings
from synchron.ui.convert_dialog import ConvertWorker
from synchron.ui.cuts import BlackDetectWorker

RATE = 8000
FF = ["ffmpeg", "-v", "error", "-y"]

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")


@pytest.fixture(scope="module", params=[(0.6, 0.0), (0.0, 0.4)], ids=["sound-later", "picture-later"])
def film(request, tmp_path_factory):
    """(a TS that is white and beeps from 3 s to 4 s in its own time, the start of its sound, of its picture)"""
    folder, (sound, picture) = tmp_path_factory.mktemp("ts"), request.param
    ts, wav = folder / "v.ts", folder / "d.wav"
    subprocess.run([*FF, "-f", "lavfi", "-i", f"color=black:s=64x36:r=25:d=6,drawbox=c=white:t=fill:enable='between(t,"
                    f"{3 - picture},{4 - picture})'", "-f", "lavfi", "-i",
                    f"sine=1000:r=48000:d=6,volume='between(t,{3 - sound},{4 - sound})':eval=frame", "-filter_complex",
                    f"[0]setpts=PTS+{picture}/TB[v];[1]asetpts=PTS+{sound}/TB[a]", "-map", "[v]", "-map", "[a]",
                    "-c:v", "mpeg2video", "-c:a", "ac3", str(ts)], check=True)
    subprocess.run([*FF, "-f", "lavfi", "-i", "sine=1000:r=48000:d=5,volume='between(t,1,2)':eval=frame", str(wav)],
                   check=True)
    return str(ts), str(wav), sound, picture


def beep(path: str, track: int = 0, start: float = 0.0) -> float:
    return np.argmax(np.abs(decode_samples("ffmpeg", path, RATE, True, track, start=start)) > 1500) / RATE


def test_the_waveform_the_scenes_and_the_black_screens_have_the_files_time(film):
    ts = film[0]
    picture = codecs.lost_start(ts, "ffprobe", "v:0")
    assert beep(ts, start=codecs.lost_start(ts, "ffprobe", "a:0")) == pytest.approx(3, abs=0.05)
    white = read_pictures("ffmpeg", ts, start=picture).mean(axis=(1, 2)) > 128
    assert np.argmax(white) / 10 == pytest.approx(3, abs=0.11)
    found, worker = [], BlackDetectWorker("ffmpeg", ts, 6, start=picture)
    worker.done.connect(found.extend)
    worker.run()
    assert found[0][1] == pytest.approx(3, abs=0.05)


@pytest.mark.parametrize("keep", [False, True])
def test_the_exported_dub_is_on_the_picture(film, tmp_path, keep):
    ts, wav, _, _ = film
    out = str(tmp_path / "o.mkv")
    Exporter(FFTools("ffmpeg", "ffprobe")).export(SyncProfile(
        video_path=ts, audio_path=wav, sync=SyncSettings(offset_ms=2000),
        export=ExportSettings(container="mkv", audio_codec="ac3", keep_original_audio=keep)), out)
    white = read_pictures("ffmpeg", out).mean(axis=(1, 2)) > 128
    assert np.argmax(white) / 10 == pytest.approx(beep(out), abs=0.11)


@pytest.mark.parametrize("offset", [0.0, 300.0, 1000.0, -500.0])
def test_a_copied_dub_starts_at_its_first_sound(film, tmp_path, offset):
    ts, _, sound, _ = film
    video, out = str(tmp_path / "v.mkv"), str(tmp_path / "o.mkv")
    subprocess.run([*FF, "-f", "lavfi", "-i", "color=s=64x36:r=25:d=6", video], check=True)
    Exporter(FFTools("ffmpeg", "ffprobe")).export(SyncProfile(
        video_path=video, audio_path=ts, sync=SyncSettings(offset_ms=offset),
        export=ExportSettings(container="mkv", audio_codec="auto")), out)
    assert beep(out) == pytest.approx(3 - sound + offset / 1000, abs=0.05)


def test_the_converted_sound_alone_starts_as_late_as_in_the_film(film, tmp_path):
    ts, _, sound, _ = film
    settings = convert.ConvertSettings("flac", with_picture=False, out_dir=str(tmp_path))
    ConvertWorker(FFTools("ffmpeg", "ffprobe"), [(0, convert.probe(ts, "ffprobe"))], settings).run()
    start = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=start_time", "-of", "csv=p=0",
                            str(tmp_path / "v [FLAC].mka")], capture_output=True, text=True, check=True).stdout
    assert float(start) == pytest.approx(sound, abs=0.05)
