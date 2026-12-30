"""Find black screens: Cancel also works before FFmpeg has started."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from synchron.ui.cuts import BlackDetectWorker


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_stopping_before_it_started_ends_ffmpeg(tmp_path):
    video = str(tmp_path / "v.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x36:r=25:d=600", "-c:v", "mpeg4", video],
                   check=True)
    results, w = [], BlackDetectWorker("ffmpeg", video, 600)
    w.done.connect(results.append)
    w.stop()
    w.run()
    assert w._proc.returncode != 0 and not results
