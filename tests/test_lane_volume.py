"""The video and the dub can be made louder or quieter: heard in the preview and seen in the waveform."""
from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from synchron.gui.player_widget import PreviewPlayer
from synchron.gui.waveform_widget import WaveformWidget


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def test_a_louder_lane_makes_only_the_other_one_that_is_heard_quieter():
    p = PreviewPlayer()
    p._vol.setValue(80)

    def volumes():
        return pytest.approx((p._video_out.volume(), p._audio_out.volume()), abs=0.001)
    p.set_video_muted(True)
    p.set_gain("dub", 20)
    p.set_gain("video", 30)                 # it isn't heard: the dub stays
    assert volumes() == (1.0, 0.8)
    p.set_video_muted(False)
    assert volumes() == (1.0, 0.8 * 10 ** -0.5)
    p.set_gain("video", -20)
    assert volumes() == (0.01, 0.8)
    p.deleteLater()


@pytest.mark.parametrize("db, share", [(0, 0.25), (6, 0.5), (30, 1.0)])
def test_the_waveform_grows_with_it_up_to_its_lane(db, share):
    w = WaveformWidget()
    w.resize(600, 300)
    w.set_video_waveform(np.full(1000, 0.25, np.float32), 10.0)
    w.gains["video"].setValue(db)
    image, seen = w.canvas.grab().toImage(), w.canvas._colors.video.name()
    height = sum(image.pixelColor(300, y).name() == seen for y in range(image.height() // 2))
    assert height / (image.height() / 2) == pytest.approx(share * 0.9, abs=0.03)
    w.deleteLater()
