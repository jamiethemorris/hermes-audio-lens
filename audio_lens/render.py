"""Blockwise float channel math and a single shared PCM16 conversion gain."""
from __future__ import annotations

from contextlib import ExitStack
import io
import wave

import numpy as np


def _blocks(track, channels, names):
    output, offset, frames = track
    output.seek(offset)
    remaining = frames
    while remaining:
        count = min(remaining, 32768)
        block = output.read(count * channels * 4)
        samples = np.frombuffer(block, dtype="<f4").reshape(count, channels).astype("float64")
        if not np.isfinite(samples).all():
            raise ValueError("non-finite samples")
        if channels == 1:
            yield (samples[:, 0],)
        else:
            left, right = samples.T
            parts = {"Left": left, "Right": right, "Mid": (left + right) / 2, "Side": (left - right) / 2}
            yield tuple(parts[name] for name in names)
        remaining -= count


def _gain(tracks, channels, names):
    # Asymmetric signed range. Never increase gain, even on a quiet excerpt.
    scale = 1.0
    for track in tracks:
        for block in _blocks(track, channels, names):
            for samples in block:
                scale = max(scale, float(samples.max()) * 32768 / 32767, -float(samples.min()))
    return 1 / scale


def _encode(track, channels, names, rate, gain):
    files = [io.BytesIO() for name in names]
    with ExitStack() as stack:
        writers = []
        for f in files:
            writer = stack.enter_context(wave.open(f, "wb"))
            writer.setparams((1, 2, rate, track[2], "NONE", ""))
            writers.append(writer)
        for block in _blocks(track, channels, names):
            for writer, samples in zip(writers, block, strict=True):
                pcm = np.rint(samples * (gain * 32768))
                if pcm.min() < -32768 or pcm.max() > 32767:
                    raise ValueError("PCM overflow")
                writer.writeframesraw(pcm.astype("<i2").tobytes())
    return [f.getvalue() for f in files]


def encode(tracks, channels, names, rate):
    gain = _gain(tracks, channels, names)
    waves = tuple(w for track in tracks for w in _encode(track, channels, names, rate, gain))
    return waves, gain
