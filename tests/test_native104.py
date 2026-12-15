"""Portable checks for native tool registration and source admission. No host needed."""
import base64
import hashlib
import io
import wave
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from audio_lens import native104 as native, register
from audio_lens.settings import _DEFAULTS


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.tools = {}

        def add(**entry):
            self.tools[entry["name"]] = entry

        register(SimpleNamespace(register_tool=add))

    def test_stock_schema_and_default_denial_without_gateway(self):
        self.assertEqual(set(self.tools), {"audio_lens_listen", "audio_lens_forget"})
        for name, tool in self.tools.items():
            schema = tool["schema"]["parameters"]
            self.assertIs(schema["additionalProperties"], False)
            self.assertIn("cli", tool["default_platforms"])  # GUI policy starts here
            self.assertIn("error", tool["handler"]({}))
            if name == "audio_lens_forget":
                self.assertFalse(schema["properties"])
                continue
            self.assertIn("Conduit", tool["schema"]["description"])
            self.assertEqual(schema["required"], ["sources"])
            self.assertEqual(set(schema["properties"]), {"sources", "start", "duration", "mode", "view", "focus"})
            self.assertEqual(schema["properties"]["sources"]["maxItems"], 4)

    def test_bridge_takes_precedence(self):
        bridge = {}
        register(SimpleNamespace(register_audio_processor=bridge.update, register_tool=self.fail))
        self.assertEqual(bridge["version"], 1)

    def test_no_cross_conversation_memory_even_on_shallow_copy(self):
        from audio_lens.consent import Refused, memory

        class LiveSession:
            pass

        a, b = LiveSession(), LiveSession()
        state = memory(a)
        state.grants["source"] = "granted"
        self.assertIs(memory(a), state)
        self.assertEqual(memory(b).grants, {})
        vars(b).update(vars(a))
        with self.assertRaises(Refused):
            memory(b)

    def test_validate_before_asking(self):
        opts = native._options
        args = {"sources": ["/Music/test.WAV"]}
        self.assertEqual(opts(args, _DEFAULTS), dict(start=0, duration=None, view="mono", mode="normal", focus=None))
        for sources in (None, [], 2, "test", [False], ["a.wav"], ["/x.wav"] * 5, ["/x.wav"] * 2,
                        ["/a/../x.wav"], ["/x.bin"], ["/tmp/\n.wav"], ["//server/a.wav"], ["/dev/x.wav"]):
            with self.subTest(sources=sources), self.assertRaises(ValueError):
                opts({"sources": sources}, _DEFAULTS)
        for key in ("start", "duration"):
            for value in (None, True, False, "1", -1, float("nan"), float("inf"), 10**500):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    opts(args | {key: value}, _DEFAULTS)
        for invalid in ({"path": "extra"}, {"view": []}, {"mode": "bad"}, {"duration": 0}, {"duration": 1e-9},
                        {"mode": "focus"}, {"mode": "focus", "focus": [200, True]}, {"focus": None},
                        {"mode": "focus", "focus": [100, 5000]}, {"focus": [100, 200]},
                        {"view": "all", "sources": ["/a.wav", "/b.wav"]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                opts(args | invalid, _DEFAULTS)
        with self.assertRaises(ValueError):
            opts(args | {"view": "left_right"}, _DEFAULTS | {"views": 1})
        with self.assertRaises(ValueError):
            opts(args | {"mode": "focus", "focus": [200, 800]}, _DEFAULTS | {"focus_width_hz": 500})


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "source.wav"
        self.content = b"abcd" * 524289
        self.source.write_bytes(self.content)

    def test_snapshot_verified_rewound_and_anonymous(self):
        stamp = native._metadata(self.source)
        with tempfile.TemporaryFile() as target:
            digest = native._snapshot(self.source, stamp, target)
            self.assertEqual(digest, hashlib.sha256(self.content).hexdigest())
            self.assertEqual(os.fstat(target.fileno()).st_nlink, 0)
            self.assertEqual(target.read(), self.content)
        replacement = self.root / "new.wav"
        replacement.write_bytes(self.content[::-1])
        replacement.replace(self.source)
        with tempfile.TemporaryFile() as target, self.assertRaises((ValueError, OSError)):
            native._snapshot(self.source, stamp, target)
        self.assertNotEqual(stamp, native._metadata(self.source))

    def test_no_symlinks_hardlinks_empty_fifo_or_executables(self):
        link = self.root / "link.wav"
        link.symlink_to(self.source)
        parent = self.root / "alias"
        parent.symlink_to(self.root)
        empty = self.root / "empty.wav"
        empty.touch()
        fifo = self.root / "pipe.wav"
        os.mkfifo(fifo)
        for path in (link, parent / self.source.name, empty, fifo, self.root):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                native._metadata(path)
        self.source.chmod(0o755)
        with self.assertRaises(ValueError):
            native._metadata(self.source)
        self.source.chmod(0o600)
        os.link(self.source, self.root / "hard.wav")
        with self.assertRaises(ValueError):
            native._metadata(self.source)

    def test_source_that_changes_while_being_copied_never_becomes_a_verified_request(self):
        # A sparse, bounded fixture exercises the long-copy checkpoint and final
        # metadata comparison without a clock race or privileged file hooks.
        with self.source.open("ab") as stream:
            stream.truncate(64 * 1024**2 + 1)
        stamp = native._metadata(self.source)
        with tempfile.TemporaryFile() as target, self.assertRaisesRegex(ValueError, "changed"):
            native._snapshot(self.source, stamp, target, lambda: os.utime(self.source, ns=(0, 0)))
        with self.assertRaises(native.Refused):
            native._space_required(2**63)

    def test_verified_input_retains_frame_labels_modes_and_shared_gain(self):
        import numpy as np
        from audio_lens.windows import prepare

        phase = np.arange(48000 * 2) * (2 * np.pi * 16000 / 48000)
        signal = np.sign(np.cos(phase)) * 32760
        with wave.open(str(self.source), "wb") as wav:
            wav.setparams((2, 2, 48000, 0, "NONE", ""))
            wav.writeframes(np.column_stack((signal, signal / 4)).astype("<i2").tobytes())
        with tempfile.TemporaryFile() as snapshot:
            digest = native._snapshot(self.source, native._metadata(self.source), snapshot)
            for mode, frames in (("half_speed", 48000), ("double_speed", 12000), ("high_band", 48000),
                                 ("high_shift", 24000), ("focus", 24000)):
                focus = [15000, 17000] if mode == "focus" else None
                result, _ = prepare([(snapshot, ".wav", digest)], start=1 + 1 / 48000, duration=0.5,
                                    view="all", mode=mode, focus=focus, config=_DEFAULTS, remaining_seconds=600)
                label = result["content"][0]["text"]
                self.assertIn("[1.00002083333, 1.50002083333)", label)
                self.assertIn("next start=1.50002083333", label)
                self.assertIn("fallback", label)
                self.assertNotIn(str(self.source), label)
                self.assertIn(mode, result["text_summary"])
                pcm = []
                for part in result["content"][1::2]:
                    data = base64.b64decode(part["input_audio"]["data"], validate=True)
                    with wave.open(io.BytesIO(data)) as wav:
                        self.assertEqual(wav.getnframes(), frames)
                        pcm.append(np.frombuffer(wav.readframes(frames), "<i2").astype(float))
                left, right, mid, side = pcm
                np.testing.assert_allclose(left / 4, right, atol=1)
                np.testing.assert_allclose((left + right) / 2, mid, atol=1)
                np.testing.assert_allclose((left - right) / 2, side, atol=1)
                if mode == "high_shift":
                    self.assertIn("shared gain=0.", result["text_summary"])
                    self.assertGreater(np.max(abs(left)), 32000)
