"""Per-chat index of verified sources. No media I/O or persistent storage."""
import time

_MIB = 1024 ** 2
_MAX_CLIPS = 4096


def defer(sources, policy):
    """Keep a comparison together: either all are immediately audible or none are."""
    if any(s.size > policy["attachment_mib"] * _MIB for s in sources):
        raise ValueError("attachment")
    large = (len(sources) > policy["views"] or any(s.size > 25 * _MIB for s in sources)
             or sum(s.size for s in sources) > 50 * _MIB)
    if large and not policy["defer_large"]:
        raise ValueError("limit")
    return large


def _trim(entries, limit):
    """Keep the newest IDs. Excerpts of the same original share its byte charge."""
    versions = set()
    for index, source in enumerate(reversed(entries.values())):
        version = (source.path, source.digest)
        if version not in versions:
            versions.add(version)
            limit -= source.size
        if limit < 0 or index >= _MAX_CLIPS:
            for key in tuple(entries)[:len(entries) - index]:
                del entries[key]
            return


def prune(clips, policy, sources=(), *, now=None):
    """Expire metadata and admit a whole batch or none. Caller owns chat isolation.

    Expiry and reduced quotas always apply. With automatic cleanup disabled,
    refuse new entries rather than evicting current clips to make room.
    """
    now = time.monotonic() if now is None else now
    cutoff = now - policy["cache_hours"] * 3600
    limit = policy["cache_mib"] * _MIB
    for key, source in tuple(clips.items()):
        if source.created <= cutoff:
            del clips[key]
    _trim(clips, limit)
    if not sources:
        return True
    proposed = clips.copy()
    for source in sources:
        if source.created <= cutoff or proposed.setdefault(source.key, source) != source:
            return False
    _trim(proposed, limit)
    if any(s.key not in proposed for s in sources):
        return False
    if not policy["auto_cleanup"] and not clips.keys() <= proposed.keys():
        return False
    clips.clear()
    clips.update(proposed)
    return True
