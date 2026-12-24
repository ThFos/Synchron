"""The waveform keeps the 16-bit samples as they were read, and still draws them at full height."""
import numpy as np

from synchron.gui.hdwave import HD


def test_the_samples_are_not_copied_and_the_loudest_is_full_height():
    samples = np.full(32 * 20 + 5, 100, np.int16)
    samples[40] = -32768                                    # abs() of it doesn't fit in 16 bits
    samples[-1] = 16384                                     # in the last, shorter block
    hd = HD(samples, 8000)
    assert hd.raw is samples
    assert hd.l1[1] == 1 and hd.l1[-1] == 0.5 and hd.l1[0] < 0.01
    assert abs(samples[40] * hd.scale) == 1
