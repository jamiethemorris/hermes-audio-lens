"""Read one profile-scoped snapshot per call, never write host configuration."""

from collections.abc import Mapping
from pathlib import Path

_LIMITS = dict(attachment_mib=256, request_seconds=700, excerpt_seconds=700,
               calls_per_turn=16, turn_seconds=1800, views=4, cache_mib=51200,
               cache_hours=168, reset_generation=2147483647)
_DEFAULTS = dict(
    process_native_audio=False, attachment_mib=256, request_seconds=0,
    excerpt_seconds=0, calls_per_turn=8, turn_seconds=600, views=4,
    cache_mib=10240, cache_hours=24, defer_large=True, auto_cleanup=True,
    warn_budget=True, high_low_hz=12000, high_high_hz=22500, shift_hz=11500,
    focus_center_hz=3000, focus_width_hz=2000,
    reset_generation=1, confirm_local=False, allowed_folders=[],
)
_BLOCKED_PREFIXES = ("/dev/", "/proc/", "/sys/", "/etc/", "/private/etc/", "/private/var/db/")
_BLOCKED_SEGMENTS = {".ssh", ".aws", ".gnupg", ".git", ".kube", "keychains"}


def _validate_folders(value):
    if type(value) is not list:
        raise ValueError("allowed_folders must be list.")
    folders = []
    for item in value:
        if type(item) is not str or not item.isprintable() or not item.startswith("/"):
            raise ValueError("allowed_folders entries must be absolute paths.")
        normalized = item.rstrip("/")
        if not normalized:
            raise ValueError("allowed_folders cannot include filesystem root.")
        parts = normalized.split("/")[1:]
        if any(part in ("", ".", "..") for part in parts):
            raise ValueError("allowed_folders entries must be normalized paths.")
        lower = normalized.casefold() + "/"
        if lower.startswith(_BLOCKED_PREFIXES) or set(lower.split("/")) & _BLOCKED_SEGMENTS:
            raise ValueError("allowed_folders cannot include protected directories.")
        folders.append(str(Path(normalized)))
    return folders


def policy():
    """Return flat, plugin-owned settings for the current Hermes profile."""
    from hermes_cli.config import load_config_readonly

    section = load_config_readonly()
    for key in ("plugins", "entries", "audio_lens", "settings"):
        section = section.get(key, {})
        if not isinstance(section, Mapping):
            raise ValueError("Check the Audio Lens settings section.")

    result = {}
    for key, default in _DEFAULTS.items():
        value = section.get(key, default)
        if key == "allowed_folders":
            result[key] = _validate_folders(value)
            continue
        if type(value) is not type(default):
            raise ValueError(f"{key} must be {type(default).__name__}.")
        minimum = 0 if key in ("request_seconds", "excerpt_seconds") else 1
        if key in _LIMITS and not minimum <= value <= _LIMITS[key]:
            raise ValueError(f"{key} must be {minimum}–{_LIMITS[key]}.")
        result[key] = value

    low, high = result["high_low_hz"], result["high_high_hz"]
    if not 1000 <= low <= high - 500 or high > 23000:
        raise ValueError("Keep high_low_hz and high_high_hz within 1000–23000 Hz, at least 500 Hz apart.")
    if not 1 <= result["shift_hz"] <= low - 100:
        raise ValueError("Keep shift_hz positive and at least 100 Hz below high_low_hz.")
    width = result["focus_width_hz"]
    if not 100 <= width <= 2000:
        raise ValueError("focus_width_hz must be 100–2000.")
    if not 100 + width / 2 <= result["focus_center_hz"] <= 12000:
        raise ValueError("Keep focus_center_hz at least 100 Hz above half focus_width_hz and at most 12000 Hz.")
    return result
