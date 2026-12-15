"""Synthetic attachment policy tests. No Hermes installation or media library required."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from mix_listener import library


MIB = 1024**2
POLICY = dict(attachment_mib=256, cache_mib=10240, cache_hours=24,
              defer_large=True, auto_cleanup=True, views=4)


def clip(key, size=1, **attrs):
    return SimpleNamespace(key=key, path=Path(key + ".wav"), digest=key.encode(),
                           size=size, **attrs)


class AttachmentTests(unittest.TestCase):
    def test_defer_whole_group(self):
        short = clip("a")
        full = clip("b", 25 * MIB)
        large = clip("c", 64 * MIB)
        self.assertFalse(library.defer([short, full], POLICY))
        self.assertTrue(library.defer([short, large], POLICY))
        self.assertTrue(library.defer([full, full, short], POLICY))
        self.assertTrue(library.defer([short] * 5, POLICY))
        self.assertTrue(library.defer([short, full], dict(POLICY, views=1)))
        for policy in (dict(POLICY, defer_large=False), dict(POLICY, attachment_mib=32)):
            with self.assertRaises(ValueError):
                library.defer([short, large], policy)

    def test_expiry_and_eviction_never_touch_files(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            path = Path(folder) / "original.wav"
            path.write_bytes(b"original")
            policy = dict(POLICY, cache_hours=1, cache_mib=1)
            first = clip("first", MIB, created=10)
            first.path = path
            clips = {first.key: first}
            nxt = clip("next", MIB, created=100)
            self.assertFalse(library.prune(clips, dict(policy, auto_cleanup=False), [nxt], now=100))
            self.assertEqual(clips, {first.key: first})
            self.assertTrue(library.prune(clips, policy, [nxt], now=100))
            self.assertEqual(clips, {nxt.key: nxt})
            library.prune(clips, policy, now=3699)
            self.assertIn(nxt.key, clips)
            library.prune(clips, dict(policy, auto_cleanup=False), now=3700)
            self.assertFalse(clips)
            self.assertEqual(path.read_bytes(), b"original")

    def test_distinct_versions_charged_once_no_partial_insert(self):
        from copy import copy
        policy = dict(POLICY, cache_mib=1)
        original = clip("original", MIB, created=10)
        crop = copy(original)
        crop.key = "excerpt"
        clips = {}
        self.assertTrue(library.prune(clips, policy, [original, crop], now=10))
        other = copy(crop)
        other.key = "different"
        other.digest = b"updated"
        self.assertFalse(library.prune(clips, policy, [original, other], now=11))
        self.assertEqual(list(clips), [original.key, crop.key])

    def test_keys_cannot_be_rebound_or_revived(self):
        first = clip("same", created=0)
        other = clip("same", created=2)
        other.digest = b"other"
        clips = {}
        self.assertFalse(library.prune(clips, POLICY, [first, other], now=2))
        self.assertFalse(clips)
        self.assertTrue(library.prune(clips, POLICY, [first], now=2))
        self.assertFalse(library.prune(clips, POLICY, [other], now=3))
        self.assertIs(clips[first.key], first)
        self.assertFalse(library.prune(clips, POLICY, [first], now=86400))
        self.assertFalse(clips)

    def test_count_bound_and_quota_reduction(self):
        clips = {}
        sources = [clip(str(i), 512, created=i) for i in range(4096)]
        self.assertTrue(library.prune(clips, POLICY, sources, now=4096))
        self.assertTrue(library.prune(clips, POLICY, [clip("last", 512, created=4096)], now=4096))
        self.assertEqual(len(clips), 4096)
        self.assertNotIn("0", clips)
        library.prune(clips, dict(POLICY, auto_cleanup=False, cache_mib=1), now=4097)
        self.assertEqual(len(clips), 2048)
        self.assertIn("last", clips)
