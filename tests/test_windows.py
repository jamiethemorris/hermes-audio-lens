"""Offline stock tool windows: verified anonymous synthetic sources in, labeled WAVs out."""
import base64
import hashlib
import io
import math
import struct
import subprocess
import tempfile
import unittest
import wave
from unittest.mock import patch

from mix_listener.processor import RATE
from mix_listener.settings import _DEFAULTS
from mix_listener.windows import prepare


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.config = _DEFAULTS.copy()

    def stereo(self, frames, level=0.25, rate=RATE):
        source = self.enterContext(tempfile.TemporaryFile())
        size = frames * 8
        source.write(struct.pack('<4sI8sIHHIIHH4sI', b'RIFF', 36 + size, b'WAVEfmt ',
                                 16, 3, 2, rate, rate * 8, 8, 32, b'data', size))
        block = struct.pack('<ff', level, -level / 2) * rate
        for first in range(0, frames, rate):
            source.write(block[:(frames - first) * 8])
        source.seek(0)
        return source, '.wav', hashlib.file_digest(source, 'sha256').hexdigest()

    def prepare(self, *sources, **options):
        args = dict(start=0, duration=None, view='mono', mode='normal', focus=None,
                    config=self.config, remaining_seconds=600)
        return prepare(list(sources), **(args | options))

    def unpack(self, payload):
        self.assertIs(payload['_multimodal'], True)
        parts = payload['content']
        for label, part in zip(parts[::2], parts[1::2], strict=True):
            self.assertEqual((label['type'], part['type']), ('text', 'input_audio'))
            self.assertEqual(part['input_audio']['format'], 'wav')
            data = base64.b64decode(part['input_audio']['data'], validate=True)
            self.assertLessEqual(len(data), 36 * 1024**2)
            with wave.open(io.BytesIO(data)) as wav:
                self.assertEqual(wav.getparams()[:3], (1, 2, RATE))
                yield label['text'], wav.getnframes(), struct.unpack('<h', wav.readframes(1))[0]

    def test_aligned_stereo_order_and_single_protective_gain(self):
        a, b = self.stereo(RATE, 2.), self.stereo(RATE, 0.25)
        payload, cost = self.prepare(a, b, view='left_right', start=1 / RATE, duration=0.25)
        self.assertEqual(cost, 1.)
        labels, frames, samples = zip(*self.unpack(payload))
        self.assertEqual(frames, (12000,) * 4)
        self.assertEqual(samples, (32767, -16384, 4096, -2048))
        for i, text in enumerate(labels):
            self.assertIn(f'Source {1 + i // 2}', text)
            self.assertIn((a, b)[i // 2][2][:12], text)
            self.assertIn(('Left', 'Right')[i % 2], text)
            self.assertIn('shared gain=0.', text)
            self.assertIn('[2.08333333333e-05, 0.250020833333)', text)
            self.assertIn('source Hz', text)
        self.assertIn('next start=0.250020833333', payload['text_summary'])

    def test_unequal_ends_stop_at_shortest_and_identify_remaining_sources(self):
        sources = [self.stereo(n) for n in (48000, 36000, 24000, 24000)]
        payload, cost = self.prepare(*sources, start=0.25)
        self.assertEqual(cost, 1.)
        self.assertEqual([n for _, n, _ in self.unpack(payload)], [12000] * 4)
        summary = payload['text_summary']
        self.assertIn('decoded end: 3, 4', summary)
        self.assertIn('next start=0.5', summary)
        self.assertIn('sources 1, 2 only', summary)
        with self.assertRaisesRegex(ValueError, 'duration'):
            self.prepare(*sources, start=0.25, duration=0.25 + 1 / RATE)

    def test_transformed_budget_uses_both_timelines_and_saved_limits(self):
        source = self.stereo(RATE * 3)
        self.config.update(request_seconds=8, excerpt_seconds=1)
        for mode, seconds, output, cost in [('normal', 7, 48000, 4), ('half_speed', 7, 84000, 7),
                                            ('high_band', 8.5, 96000, 8), ('double_speed', 1.5, 9000, 1.5)]:
            with self.subTest(mode=mode):
                payload, charged = self.prepare(source, mode=mode, view='all', remaining_seconds=seconds)
                self.assertEqual(charged, cost)
                self.assertEqual([n for _, n, _ in self.unpack(payload)], [output] * 4)
                summary = payload['text_summary']
                self.assertIn(mode, summary)
                if mode == 'half_speed':
                    self.assertIn('source seconds = start + elapsed / 2', summary)
                    self.assertIn('source Hz = heard Hz x 2', summary)
                count = output // 2 if mode in ('half_speed', 'high_band') else cost * RATE / 4
                with self.assertRaisesRegex(ValueError, 'omit duration'):
                    self.prepare(source, mode=mode, view='all', remaining_seconds=seconds,
                                 duration=(count + 1) / RATE)
        with self.assertRaisesRegex(ValueError, 'outputs'):
            self.prepare(source, source, view='all')
        self.config.update(views=1)
        with self.assertRaisesRegex(ValueError, 'outputs'):
            self.prepare(source, view='mid_side')

    def test_bad_controls_and_unusable_windows_return_safe_errors(self):
        source = self.stereo(1000)
        for field in ('duration', 'start', 'remaining_seconds'):
            for value in (False, 'private', -1, float('inf'), float('nan'), 10**500):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError) as refusal:
                        self.prepare(source, **{field: value})
                    self.assertNotIn('private', str(refusal.exception))
        for args in (dict(view=[]), dict(view='private'), dict(mode='private'), dict(focus=[20, 200]),
                     dict(mode='focus', focus=[500, True]), dict(duration=0), dict(duration=1e-10),
                     dict(start=1), dict(remaining_seconds=0.1 / RATE)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError) as refusal:
                    self.prepare(source, **args)
                self.assertNotIn('private', str(refusal.exception))
        for requests in ([], [source] * 5, [('private', '.wav', source[2])]):
            with self.assertRaises(ValueError) as refusal:
                self.prepare(*requests)
            self.assertNotIn('private', str(refusal.exception))

    def test_guarded_containers_use_decoded_not_nominal_duration(self):
        for suffix, codec, mux in [('.aac', 'aac', 'adts'), ('.opus', 'libopus', 'ogg'),
                                   ('.ogg', 'vorbis', 'ogg'), ('.mp3', 'libmp3lame', 'mp3'),
                                   ('.m4a', 'alac', 'ipod'), ('.mp4', 'aac', 'mp4'),
                                   ('.flac', 'flac', 'flac'), ('.aiff', 'pcm_s24be', 'aiff')]:
            with self.subTest(suffix=suffix), tempfile.TemporaryFile() as snapshot:
                subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                                'sine=frequency=440:sample_rate=44100:duration=0.3', '-ac', '2',
                                '-c:a', codec, '-strict', 'experimental', '-f', mux, '-fd', '1', 'fd:'],
                               stdout=snapshot, check=True, timeout=10)
                snapshot.seek(0)
                source = snapshot, suffix, hashlib.file_digest(snapshot, 'sha256').hexdigest()
                payload, cost = self.prepare(source, start=0.125)
                [(text, frames, _)] = self.unpack(payload)
                self.assertGreater(frames, RATE // 10)
                self.assertLess(frames, RATE // 3)
                self.assertEqual(cost, frames / RATE)
                self.assertIn(f'[0.125, {0.125 + cost:.12g})', text)
                self.assertIn('decoded end', text)
                if suffix in ('.aac', '.opus', '.mp3'):
                    self.assertIn('padding', text)
                if suffix in ('.aiff', '.flac', '.m4a'):
                    self.assertEqual(frames, 8400)

    def test_guarded_fd_only_decode_even_after_buffered_read(self):
        source = self.stereo(RATE)
        snapshot = source[0]
        snapshot.seek(0)
        snapshot.read(12)
        with patch('subprocess.run', wraps=subprocess.run) as run:
            self.prepare(source, duration=0.25)
            args, kwargs = run.call_args
            cmd = args[0]
            self.assertIs(kwargs['stdin'], snapshot)
            self.assertEqual(cmd[cmd.index('-protocol_whitelist') + 1], 'fd')
            self.assertEqual(cmd[cmd.index('-i') + 1], 'fd:')
            self.assertIn('end_sample=12001', cmd[cmd.index('-af') + 1])
            self.assertIn('-fs', cmd)
            self.assertLessEqual(kwargs['timeout'], 25)
        with patch('subprocess.run') as run:
            for suffix in ('.opus', '.aac'):
                with self.assertRaises(ValueError):
                    self.prepare((snapshot, suffix, source[2]))
            with self.assertRaisesRegex(ValueError, 'omit duration'):
                self.prepare(source, duration=(32 * 1024**2 // 2 + 1) / RATE)
            run.assert_not_called()

    def test_receipt_preserves_scope_and_configured_mapping_without_audio(self):
        source = self.stereo(RATE)
        self.config.update(focus_center_hz=2500, focus_width_hz=1000)
        payload, _ = self.prepare(source, start=0.75, view='mid_side', mode='focus', focus=[10500, 11500])
        summary = payload['text_summary']
        for phrase in (source[2][:12], 'mid_side', 'focus 10500-11500 Hz', 'source Hz = heard Hz +8500',
                       'Before start not included', 'fallback'):
            self.assertIn(phrase, summary)
        with self.assertRaisesRegex(ValueError, 'focus'):
            self.prepare(source, mode='focus', focus=[10500, 11501])

    def test_fractional_turn_at_frame_boundary_and_odd_double_speed(self):
        source = self.stereo(RATE * 2)
        for remaining, frames in [(math.nextafter(5 / RATE, 0), 4), (27 / RATE, 27)]:
            with self.subTest(remaining=remaining):
                payload, cost = self.prepare(source, remaining_seconds=remaining, mode='double_speed')
                self.assertEqual(cost, frames / RATE)
                self.assertLessEqual(cost, remaining)
                self.assertEqual([n for _, n, _ in self.unpack(payload)], [(frames + 1) // 2])
        self.config.update(turn_seconds=1)
        with self.assertRaisesRegex(ValueError, 'omit duration'):
            self.prepare(source, duration=1.1)

    def test_long_high_resolution_stereo_continuation_and_last_partial(self):
        frames = RATE * 245 + 1
        source = self.stereo(frames * 2, rate=96000)
        first, cost = self.prepare(source, view='left_right')
        chunk = 32 * 1024**2 // 4
        self.assertEqual([n for _, n, _ in self.unpack(first)], [chunk, chunk])
        self.assertEqual(cost, 2 * chunk / RATE)
        self.assertIn(f'next start={chunk / RATE:.12g}', first['text_summary'])
        last, cost = self.prepare(source, view='left_right', start=chunk / RATE)
        self.assertEqual([n for _, n, _ in self.unpack(last)], [frames - chunk] * 2)
        self.assertEqual(cost, (frames - chunk) * 2 / RATE)
        self.assertIn(f'[{chunk / RATE:.12g}, {frames / RATE:.12g})', last['text_summary'])
        self.assertIn('decoded end', last['text_summary'])
        self.assertNotIn('next start', last['text_summary'])
