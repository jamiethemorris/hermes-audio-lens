"""Portable policy checks; no running gateway or user profile."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from audio_lens import register


DEFAULTS = dict(
    process_native_audio=False, attachment_mib=256, request_seconds=0,
    excerpt_seconds=0, calls_per_turn=8, turn_seconds=600, views=4,
    cache_mib=10240, cache_hours=24, defer_large=True, auto_cleanup=True,
    warn_budget=True, high_low_hz=12000, high_high_hz=22500, shift_hz=11500,
    focus_center_hz=3000, focus_width_hz=2000,
    reset_generation=1, confirm_local=False, allowed_folders=[],
)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        api = {}
        register(SimpleNamespace(register_audio_processor=api.update))
        self.render = api["render"]

    def test_manifest_matches_policy(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("Manifest check needs PyYAML")
        manifest = Path(__file__).resolve().parents[1] / "audio_lens" / "plugin.yaml"
        fields = yaml.safe_load(manifest.read_text(encoding="utf-8"))["config_schema"]
        self.assertEqual(fields.keys(), DEFAULTS.keys())
        for key, default in DEFAULTS.items():
            field = fields[key]
            with self.subTest(key=key):
                self.assertEqual(field["type"], type(default).__name__)
                self.assertIs(type(field["default"]), type(default))
                self.assertEqual(field["default"], default)
                self.assertTrue(field["label"] and field["description"])

    def test_registered_policy_reads_new_profile_values_without_mutation(self):
        self.assertTrue(callable(getattr(self.render, "policy", None)))
        config = {}
        loader = SimpleNamespace(load_config_readonly=lambda: config)
        with patch.dict("sys.modules", {"hermes_cli.config": loader}):
            first = self.render.policy()
            self.assertIs(type(first), dict)
            self.assertEqual(first, DEFAULTS)
            saved = dict(process_native_audio=True, request_seconds=153, trusted_folders=["/"],
                         route="other", rate=44100, gain=2)
            config["plugins"] = {"entries": {"audio_lens": {"settings": saved}}}
            changed = self.render.policy()
            self.assertEqual(changed, dict(DEFAULTS, process_native_audio=True, request_seconds=153))
            changed["request_seconds"] = 12
            saved["auto_cleanup"] = False
            self.assertEqual(self.render.policy(), dict(DEFAULTS, process_native_audio=True,
                                                       request_seconds=153, auto_cleanup=False))
            self.assertEqual(first, DEFAULTS)
            self.assertEqual(saved["request_seconds"], 153)

    def read(self, settings):
        config = {"plugins": {"entries": {"audio_lens": {"settings": settings}}}}
        loader = SimpleNamespace(load_config_readonly=lambda: config)
        with patch.dict("sys.modules", {"hermes_cli.config": loader}):
            return self.render.policy()

    def test_rejects_invalid_types_without_echoing_values(self):
        for key, default in DEFAULTS.items():
            if type(default) is list:
                bad_values = (None, True, 1, 1.0, {}, "private", [1], ["relative"], ["/"],
                              ["/a/../b"], ["/etc/audio"], ["/Users/x/.ssh/audio"])
            else:
                wrong = 1 if type(default) is bool else True
                bad_values = (wrong, None, float(default), str(default), [], {}, "private")
            for value in bad_values:
                with self.subTest(key=key, value=value):
                    with self.assertRaisesRegex(ValueError, key) as err:
                        self.read({key: value})
                    self.assertNotIn("private", str(err.exception))
        with self.assertRaisesRegex(ValueError, "settings"):
            self.read([])

    def test_allowed_folders_normalizes_and_copies(self):
        saved = ["/Users/test/Renders/", "/tmp/mixes"]
        loaded = self.read({"allowed_folders": saved})
        self.assertEqual(loaded["allowed_folders"], ["/Users/test/Renders", "/tmp/mixes"])
        loaded["allowed_folders"].append("/other")
        self.assertEqual(self.read({"allowed_folders": saved})["allowed_folders"],
                         ["/Users/test/Renders", "/tmp/mixes"])

    def test_limits_apply_independently(self):
        limits = dict(attachment_mib=256, request_seconds=700, excerpt_seconds=700,
                      calls_per_turn=16, turn_seconds=1800, views=4, cache_mib=51200,
                      cache_hours=168)
        for key, maximum in limits.items():
            with self.subTest(key=key):
                minimum = 0 if key in ("request_seconds", "excerpt_seconds") else 1
                for value in (minimum, 1, maximum):
                    self.assertEqual(self.read({key: value})[key], value)
                for value in (minimum - 1, -1, maximum + 1, 10**100):
                    with self.assertRaisesRegex(ValueError, key):
                        self.read({key: value})

    def test_saved_limits_are_not_auto_or_migrated(self):
        for request, excerpt in [(150, 120), (300, 300), (0, 300), (300, 0)]:
            saved = dict(request_seconds=request, excerpt_seconds=excerpt)
            self.assertEqual(self.read(saved), dict(DEFAULTS, **saved))
            self.assertEqual((saved['request_seconds'], saved['excerpt_seconds']), (request, excerpt))

    def test_diagnostic_bands_keep_transition_room(self):
        valid = dict(high_low_hz=10000, high_high_hz=20000, shift_hz=9000,
                     focus_center_hz=2500, focus_width_hz=1000)
        self.assertEqual(self.read(valid), dict(DEFAULTS, **valid))
        edges = dict(high_low_hz=22500, high_high_hz=23000, shift_hz=22400,
                     focus_width_hz=100, focus_center_hz=150)
        self.assertEqual(self.read(edges), dict(DEFAULTS, **edges))
        for changes in [dict(high_low_hz=0), dict(high_high_hz=23001),
                        dict(high_high_hz=12000), dict(high_high_hz=12499),
                        dict(shift_hz=0), dict(shift_hz=11901), dict(shift_hz=12001),
                        dict(focus_width_hz=2001), dict(focus_width_hz=99),
                        dict(focus_center_hz=1099), dict(focus_center_hz=23000)]:
            with self.subTest(**changes), self.assertRaisesRegex(ValueError, "_hz"):
                self.read(changes)
