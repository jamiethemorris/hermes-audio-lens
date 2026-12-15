"""Plan one aligned window on the decoder's 48 kHz timeline, never from paths."""
import base64
import re
import subprocess

from .processor import RATE, VIEWS, perspective, render

_PCM_BYTES = 32 * 1024**2
_WAV_BYTES = 36 * 1024**2


def _window_frames(duration, outputs, up, down, config, remaining):
    if not 1 <= outputs <= config['views']:
        raise ValueError('Too many or missing mono outputs. Check sources, view and saved views limit.')
    seconds = min(remaining, config['turn_seconds'])
    if config['request_seconds']:
        seconds = min(seconds, config['request_seconds'])
    # Compare in the same units as the returned charge: float multiplication can
    # round a sub-frame remainder up, or an exact frame allowance down.
    available = round(seconds * RATE)
    if available / RATE > seconds:
        available -= 1
    # Bound both timelines. Each perspective produces a 44-byte header plus PCM16.
    frames = min((_WAV_BYTES - 44) // 2, _PCM_BYTES // (2 * outputs), available // outputs)
    limit = min(frames, frames * down // up)
    if config['excerpt_seconds']:
        limit = min(limit, config['excerpt_seconds'] * RATE)
    if limit < 1:
        raise ValueError('Insufficient audio budget for this turn. Do not retry.')
    if duration is None:
        return limit
    if duration > limit / RATE:
        raise ValueError('Window exceeds audio limits. Shorten or omit duration for automatic sizing.')
    count = round(duration * RATE)
    if count < 1:
        raise ValueError('Choose a duration of at least one 48 kHz frame.')
    return count


def _summary(requests, first, count, output, gain, mapping, lengths):
    end = first + count
    mapping = mapping or 'normal; source Hz unchanged; source seconds = start + elapsed.'
    summary = (f'Source [{first / RATE:.12g}, {end / RATE:.12g})s; '
               f'48 kHz mono PCM16, shared gain={gain:.9g}; {mapping} '
               f'source timeline at 48 kHz, frames [{first}, {end}); playback {output / RATE:.12g}s each.')
    if first:
        summary += ' Before start not included.'
    ended = [str(i) for i, length in enumerate(lengths, 1) if length == count]
    more = [str(i) for i, length in enumerate(lengths, 1) if length > count]
    if ended:
        summary += f" At decoded end: {', '.join(ended)}."
    if more:
        summary += f' Partial coverage; next start={end / RATE:.12g}'
        summary += f" for sources {', '.join(more)} only." if ended else '.'
    if any(suffix not in ('.wave', '.wav', '.aif', '.aiff', '.flac') for _, suffix, _ in requests):
        summary += ' Decoded timeline; codec delay or padding may affect alignment and endpoints.'
    summary += ' History may retain, resend or pass audio to fallback routes.'
    return summary


def prepare(requests, *, start=0, duration=None, view, mode, focus, config, remaining_seconds):
    """Return the stock tool result and aggregate seconds charged across mono outputs."""
    times = (start, remaining_seconds) if duration is None else (start, remaining_seconds, duration)
    if not all(type(v) in (int, float) and 0 <= v <= 2**31 for v in times):
        raise ValueError('Use non-negative, finite seconds for start, duration and audio budget.')
    if not isinstance(view, str) or view not in VIEWS:
        raise ValueError('Choose mono, left_right, mid_side or all.')
    names = VIEWS[view]
    try:
        up, down, mapping = perspective(mode, focus, config)
    except ValueError:
        raise ValueError('Check the mode and use a valid integer Hz pair only with focus.') from None
    outputs = len(names) * len(requests)
    first = round(start * RATE)
    count = _window_frames(duration, outputs, up, down, config, remaining_seconds)
    try:
        if any(not re.fullmatch('[a-fA-F0-9]{64}', digest) for _, _, digest in requests):
            raise ValueError
        batch = [(source, suffix, first, count) for source, suffix, _ in requests]
        waves, gain, lengths = render(batch, view, ffmpeg=('ffmpeg',), pcm_budget=_PCM_BYTES,
                                      mode=mode, focus=focus, config=config, aligned=True)
    except (ValueError, TypeError, AttributeError, OSError, ImportError, subprocess.SubprocessError):
        raise ValueError('Cannot decode the window. Check start, source format, stereo layout and FFmpeg.') from None
    if duration is not None and min(lengths) < count:
        raise ValueError('Window exceeds a decoded end. Reduce duration or omit it for the common interval.')
    count = min(count, *lengths)
    output = (count * up + down - 1) // down
    cost = max(output, count) * len(waves) / RATE
    summary = _summary(requests, first, count, output, gain, mapping, lengths)
    sources = [f'Source {i} (SHA256 {digest[:12]})' for i, (_, _, digest) in enumerate(requests, 1)]
    parts = []
    for i, wav in enumerate(waves):
        track, channel = divmod(i, len(names))
        label = f'{sources[track]} {names[channel]}: {summary}'
        parts.append({'type': 'text', 'text': label})
        audio = {'format': 'wav', 'data': base64.b64encode(wav).decode('ascii')}
        parts.append({'type': 'input_audio', 'input_audio': audio})
    receipt = f"Prepared {view} for {', '.join(sources)}. {summary}"
    return {'_multimodal': True, 'text_summary': receipt, 'content': parts}, cost
