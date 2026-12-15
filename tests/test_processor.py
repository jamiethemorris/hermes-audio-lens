"""Exercise the public processor without importing Hermes or launching a client."""
import io
import struct
import tempfile
import unittest
import wave

from types import SimpleNamespace

from mix_listener import register


def stereo(samples):
    payload = b"".join(struct.pack("<ff", left, right) for left, right in samples)
    header = struct.pack("<4sI8sIHHIIHH4sI", b"RIFF", 36 + len(payload), b"WAVEfmt ",
                         16, 3, 2, 48000, 384000, 8, 32, b"data", len(payload))
    f = tempfile.TemporaryFile()
    f.write(header + payload)
    f.seek(0)
    return f


def pcm(wav):
    with wave.open(io.BytesIO(wav)) as f:
        assert f.getparams()[:3] == (1, 2, 48000)
        return [x for x, in struct.iter_unpack("<h", f.readframes(f.getnframes()))]


class ProcessorTests(unittest.TestCase):
    def setUp(self):
        self.api = {}
        register(SimpleNamespace(register_audio_processor=self.api.update))

    def listen(self, requests, view, budget=14400000):
        return self.api["render"](requests, view, ffmpeg=("ffmpeg",), pcm_budget=budget)

    def test_half_speed_preserves_treble_without_resampling_images(self):
        import numpy as np
        for rate in (44100, 48000, 96000):
            with self.subTest(rate=rate), tempfile.TemporaryFile() as source:
                t = np.arange(rate) / rate
                tone = np.rint(8192 * np.sin(2 * np.pi * 21500 * t))
                with wave.open(source, 'wb') as writer:
                    writer.setparams((1, 2, rate, 0, 'NONE', ''))
                    writer.writeframes(tone.astype('<i2').tobytes())
                waves, gain = self.api['render']([(source, '.wav', 0, 48000)], 'mono',
                    ffmpeg=('ffmpeg',), pcm_budget=192000, mode='half_speed')
                samples = pcm(waves[0])
                self.assertEqual((len(samples), gain), (96000, 1))
                # One central second excludes the filter's edge transients. The
                # 44.1 kHz mirror at 22.6 kHz would slow down to 11.3 kHz.
                bins = abs(np.fft.rfft(samples[24000:72000])) / 24000
                with self.subTest(check='image'):
                    self.assertLess(bins[11300], bins[10750] * 1e-4)
                self.assertAlmostEqual(bins[10750], 8192, delta=8)

    def test_short_resampled_clips_retain_their_end(self):
        for rate, count in ((44100, 147), (96000, 320), (48000, 160), (192000, 384)):
            with self.subTest(rate=rate), tempfile.TemporaryFile() as source:
                with wave.open(source, 'wb') as writer:
                    writer.setparams((1, 2, rate, 0, 'NONE', ''))
                    writer.writeframes(struct.pack('<h', 4096) * count)
                waves, _ = self.listen([(source, '.wav', 0, None)], 'mono')
                samples = pcm(waves[0])
                self.assertEqual(len(samples), count * 48000 // rate)
                self.assertAlmostEqual(samples[len(samples) // 2], 4096, delta=4)

    def test_frequency_views(self):
        import numpy as np
        render = self.api['render']
        t = np.arange(24000) / 48000
        for mode, freq, expected, frames, band in [
            ('half_speed', 16000, 8000, 48000, None),
            ('double_speed', 100, 200, 12000, None),
            ('high_band', 16000, 8000, 48000, None),
            ('high_shift', 16000, 4500, 24000, None),
            ('focus', 16000, 3000, 24000, (15000, 17000)),
        ]:
            x = np.sin(2*np.pi*freq*t) * 2
            with self.subTest(mode=mode), stereo(zip(x, -x)) as a, stereo(zip(x/4, -x/4)) as b:
                requests = [(f, '.wav', 0, len(t)) for f in (a, b)]
                waves, gain = render(requests, 'mid_side', ffmpeg=('ffmpeg',),
                                     pcm_budget=14400000, mode=mode, focus=band)
                mid, loud, mid2, quiet = map(lambda w: np.array(pcm(w)), waves)
                self.assertLess(gain, 1)
                self.assertEqual(len(loud), frames)
                self.assertFalse(mid.any() or mid2.any())
                self.assertLessEqual(np.max(np.abs(loud-4*quiet)), 3)
                self.assertEqual(np.argmax(abs(np.fft.rfft(loud))) * 48000 / frames, expected)
                with self.assertRaisesRegex(ValueError, 'limit'):
                    render(requests, 'mid_side', ffmpeg=('ffmpeg',), pcm_budget=frames*8-1,
                           mode=mode, focus=band)

    def test_custom_perspective(self):
        import numpy as np
        render = self.api['render']
        config = dict(high_low_hz=10000, high_high_hz=20000, shift_hz=9000,
                      focus_center_hz=2500, focus_width_hz=1000)
        for mode, band, hz in [('focus', [10500, 11500], 2500), ('high_shift', None, 2000)]:
            x = np.sin(2*np.pi*11000*np.arange(48000)/48000)*.2
            with stereo(zip(x, x)) as f:
                waves, _ = render([(f, '.wav', 0, 48000)], 'mono', ffmpeg=('ffmpeg',),
                                  pcm_budget=96000, mode=mode, focus=band, config=config)
            self.assertEqual(np.argmax(abs(np.fft.rfft(pcm(waves[0])))), hz)
            self.assertIn(str(11000-hz), render.perspective(mode, band, config)[2])
        with self.assertRaises(ValueError):
            render.perspective('focus', [10000, 12000], config)

    def test_registration(self):
        self.assertEqual((self.api["version"], self.api["rate"]), (1, 48000))
        self.assertEqual(self.api["views"]["all"], ("Left", "Right", "Mid", "Side"))
        with self.assertRaisesRegex(RuntimeError, "bridge"):
            register(object())

    def test_crop_and_cancellation(self):
        with stereo([(0.75, 0.), (.5, .5), (.5, -.5), (.25, 0.)] * 200) as source:
            waves, gain = self.listen([(source, ".wav", 1, 3)], "all")
        self.assertEqual(gain, 1)
        self.assertEqual([pcm(w) for w in waves], [[16384, 16384, 8192], [16384, -16384, 0],
                                                   [16384, 0, 4096], [0, 16384, 4096]])

    def test_protection_keeps_relative_levels(self):
        with stereo([(2., -1.)]*300) as a, stereo([(.25, .5)]*300) as b:
            waves, gain = self.listen([(a, ".wav", 0, None), (b, ".wav", 0, None)], "left_right")
        self.assertAlmostEqual(gain, 32767/65536)
        self.assertEqual([pcm(w)[0] for w in waves], [32767, -16384, 4096, 8192])

    def test_full_mono(self):
        with stereo([(.125, .125)]*256) as f:
            waves, gain = self.listen([(f, ".wav", 0, None)], "mono")
        self.assertEqual((len(waves), gain), (1, 1.))
        self.assertEqual(pcm(waves[0]), [4096]*256)

    def test_overrun_and_partial_window(self):
        with stereo([(.5, -.5)]*512) as f:
            with self.assertRaisesRegex(ValueError, "limit"):
                self.listen([(f, ".wav", 0, None)], "mid_side", budget=2047)
            with self.assertRaisesRegex(ValueError, "range"):
                self.listen([(f, ".wav", 500, 13)], "mono")

    def test_untrusted_container(self):
        with stereo([(0., 0.)]*100) as f:
            with self.assertRaisesRegex(ValueError, "format"):
                self.listen([(f, ".mp3", 0, None)], "mono")
