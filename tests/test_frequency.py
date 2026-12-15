"""Synthetic 48 kHz signals; compare waveforms across processing boundaries."""
import unittest

import numpy as np

from mix_listener.frequency import transform


def tone(hz, frames, phase=0):
    return np.sin(2 * np.pi * hz * np.arange(frames) / 48000 + phase)


class FrequencyTests(unittest.TestCase):
    def assert_signal(self, actual, expected):
        self.assertEqual(actual.dtype, np.float64)
        self.assertEqual(actual.shape, expected.shape)
        # Compare steady state including every internal seam, not clip-edge transients.
        np.testing.assert_allclose(actual[8192:-8192], expected[8192:-8192], atol=3e-5, rtol=0)

    def test_half_speed_interpolates_without_images_or_level_changes(self):
        n = 70003
        stereo = np.column_stack((1.25 * tone(23950, n), -0.08 * tone(857, n, 0.3)))
        actual = transform(stereo, "half_speed", None)
        expected = np.column_stack((1.25 * tone(11975, 2 * n), -0.08 * tone(428.5, 2 * n, 0.3)))
        self.assert_signal(actual, expected)
        np.testing.assert_allclose(actual[::2], stereo, atol=1e-12, rtol=0)

    def test_double_speed_rejects_aliases_before_decimation(self):
        for n in (96000, 96001):
            with self.subTest(n=n):
                samples = 0.25 * tone(11900, n) + tone(12001, n) + tone(21117, n)
                actual = transform(samples[:, None], "double_speed", None)
                expected = 0.25 * tone(23800, (n + 1) // 2)
                self.assert_signal(actual, expected[:, None])

    def test_high_band_isolates_before_slowing_or_translating(self):
        n = 85001
        rejected = tone(11950, n) + tone(22550, n) + tone(601, n)
        stereo = np.column_stack((0.2 * tone(12050, n) + rejected,
                                  -0.7 * tone(22450, n, 0.5) + rejected))
        for mode, frames, low, high in (("high_band", 2 * n, 6025, 11225),
                                        ("high_shift", n, 550, 10950)):
            with self.subTest(mode=mode):
                expected = np.column_stack((0.2 * tone(low, frames),
                                            -0.7 * tone(high, frames, 0.5)))
                self.assert_signal(transform(stereo, mode, None), expected)

    def test_focus_preserves_spacing_and_phase_while_rejecting_both_flanks(self):
        n = 81017
        for low, high in ((20, 120), (4356, 4701), (21000, 23000)):
            with self.subTest(low=low, high=high):
                center = (low + high) / 2
                samples = (0.1 * tone(center, n) - 0.3 * tone(low + 12, n, 0.7)
                           + tone(low - 12, n) + tone(high + 12, n))
                actual = transform(samples[:, None], "focus", (low, high))
                expected = 0.1 * tone(3000, n) - 0.3 * tone(3000 + low + 12 - center, n, 0.7)
                self.assert_signal(actual, expected[:, None])

    def test_end_impulses_stay_aligned_without_wrap_or_channel_bleed(self):
        samples = np.zeros((96001, 2))
        samples[0, 0] = samples[-1, 1] = 1
        for mode, last in (("half_speed", 192000), ("double_speed", 48000),
                           ("high_band", 192000), ("high_shift", 96000), ("focus", 96000)):
            with self.subTest(mode=mode):
                focus = (16000, 18000) if mode == "focus" else None
                left, right = transform(samples, mode, focus).T
                self.assertEqual(np.argmax(np.abs(left)), 0)
                self.assertEqual(np.argmax(np.abs(right)), last)
                self.assertGreater(left[0], 0.01)
                self.assertAlmostEqual(left[0], right[last])
                np.testing.assert_allclose(left[8193:], 0, atol=1e-12)
                np.testing.assert_allclose(right[:-8193], 0, atol=1e-12)
