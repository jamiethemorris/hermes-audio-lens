"""Offline frequency views for already-trimmed 48 kHz float audio."""
import numpy as np


_RATE = 48000
_FFT_SIZE = 32768


def _filter(samples, taps, up, down, shift):
    """Centered FIR by overlap-save, zero extending only at the excerpt ends."""
    frames, channels = samples.shape
    length = frames * up
    output = np.empty(((length + down - 1) // down, channels))
    radius = len(taps) // 2
    step = _FFT_SIZE - 2 * radius
    response = np.fft.fft(taps, _FFT_SIZE)[:, None]
    for start in range(0, length, step):
        end = min(start + step, length)
        # Coordinates on the expanded timeline; the halo and step are even.
        first = max(0, start - radius)
        last = min(length, end + radius)
        offset = first - start + radius
        block = np.zeros((_FFT_SIZE, channels))
        block[offset:offset + last - first:up] = samples[first // up:last // up]
        filtered = np.fft.ifft(np.fft.fft(block, axis=0) * response, axis=0)
        # Discard circular overlap and compensate the linear-phase delay.
        valid = filtered[2 * radius:2 * radius + end - start:down]
        if shift:
            # Absolute frame indices keep the oscillator continuous between blocks.
            phase = (2j * np.pi * shift / _RATE) * np.arange(start, end)
            valid *= np.exp(phase)[:, None]
        index = start // down
        output[index:index + len(valid)] = valid.real
    return output


def transform(samples, mode, focus, config=None):
    """Return float64 (frames, channels) without clipping or gain matching."""
    up = 2 if mode in ("half_speed", "high_band") else 1
    down = 2 if mode == "double_speed" else 1
    shift = 0
    center = 0
    if mode == "half_speed":
        width = _RATE
    elif mode == "double_speed":
        # Leave room for the transition to finish before the 12 kHz folding point.
        width = 2 * 11950
    elif mode in ("high_band", "high_shift", "focus"):
        cfg = config or {}
        low, high = focus if mode == 'focus' else (cfg.get('high_low_hz', 12000), cfg.get('high_high_hz', 22500))
        center = (low + high) / 2
        width = high - low
        if mode == "focus":
            shift = cfg.get('focus_center_hz', 3000) - center
        elif mode == "high_shift":
            shift = -cfg.get('shift_hz', 11500)
    else:
        raise ValueError("frequency mode")

    # The longer focus kernel keeps both transitions narrow even for a 100 Hz band.
    radius = 8192 if mode == "focus" else 2048 * up
    time = np.arange(-radius, radius + 1) / (_RATE * up)
    window = np.kaiser(len(time), 11)
    # Scaling by the input rate compensates zero insertion in the slowed views.
    taps = (width / _RATE) * np.sinc(width * time) * window
    if center:
        # Keep only the positive-frequency band and restore its real-signal level.
        taps = 2 * taps * np.exp(2j * np.pi * center * time)
    return _filter(samples, taps, up, down, shift)
