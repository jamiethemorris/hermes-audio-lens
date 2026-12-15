# Hermes Audio Lens

A standalone plugin for Hermes Agent that lets GPT-6.3 Astra inspect local audio files in chat with aligned stereo splits, frequency-shifted high-end views, and uncompressed excerpts. Version 0.5.2 is currently restricted to 6.3 Astra and will not work with other audio-aware models like Gemini.

## Why this exists

Dropping an audio file into a Hermes chat works for quick context, but three quiet limitations make it unreliable for critical listening:

1. **Astra hears in mono.** Even if you upload a stereo WAV, GPT-6.3 Astra sums stereo to mono downstream. Audio Lens splits stereo files into aligned, separate mono channels (Left, Right, Mid, and Side) with shared gain, so the model can actually hear what sits on each side and what disappears in mono.
2. **Astra's hearing drops off sharply around 12-13 kHz.** In blind tone and pulse probes on the Codex route, Astra detected 13 kHz pulses but missed 14-22 kHz material at normal speed. Audio Lens can shift or slow upper-band audio down into the model's clearest hearing range (`high_shift`, `high_band`, `focus`, `half_speed`) and attaches the exact time and frequency math so the model reports original timestamps and Hz. It also uses a longer FFmpeg resampling filter (`filter_size=256`, `cutoff=0.99`) so 44.1 kHz sources do not create false high-frequency mirror tones when converted to 48 kHz.
3. **Hermes compresses or rejects larger files and non-WAV formats.** Hermes 1.0.4 converts FLAC, AIFF, ALAC, MP3, AAC, Ogg, Opus, and any WAV over 36 MiB (about two minutes of 24-bit/48 kHz stereo) into a compressed 24 kHz mono MP3 preview. Hermes Desktop also blocks attachments over 64 MiB, and attaching a file sends the whole recording up front before any tool runs. Audio Lens reads your original local file directly by path, slices uncompressed 48 kHz PCM16 excerpts, steps through long recordings automatically in consecutive windows, and compares up to four aligned takes in one call without manual splitting or format conversion.

## Views and modes

### Stereo views (`view`)

| View | Outputs per source | What it sends |
| --- | ---: | --- |
| `mono` | 1 | Mono sum (default) |
| `left_right` | 2 | Separate Left and Right channels |
| `mid_side` | 2 | Mid `(L+R)/2` and Side `(L-R)/2` |
| `all` | 4 | Left, Right, Mid, and Side in order |

All outputs in a single call share one protective gain, preserving relative level differences without loudness-matching separate bounces. Side reveals channel differences, not pan direction, and separate mono clips are a workaround rather than true binaural hearing.

### Diagnostic modes (`mode`)

| Mode | What it does |
| --- | --- |
| `normal` | Original speed and pitch (default) |
| `half_speed` | 0.5x speed, one octave down, twice the duration (useful for transients and dense parts) |
| `double_speed` | 2x speed, one octave up, half the duration (low-pass filtered first to avoid aliasing; useful for bass) |
| `high_band` | Isolates 12-22.5 kHz, then slows it to half speed |
| `high_shift` | Isolates 12-22.5 kHz and shifts it down 11.5 kHz without changing timing |
| `focus` | Isolates a custom band (`focus: [low, high]` in Hz, 100-2000 Hz wide within 20-23000 Hz) and centers it at 3 kHz |

Frequency-shifted views alter harmonic relationships and are meant for finding details (hiss, clicks, sibilance, air), not judging natural tonal balance.

## Example prompts

Give Hermes absolute paths on the machine running the gateway:

- "Listen to `/path/to/mix-v1.wav` and `/path/to/mix-v2.wav` from 1:12 to 1:32. Compare the vocal in mono, then check Left/Right and Mid/Side."
- "Check the top end of `/path/to/master.flac` from 0:45 to 1:00. Listen normally first, then run `high_shift`, then focus on any harsh band."
- "Listen to `/path/to/field.wav` between 12 and 18 seconds. Compare left and right, then slow it down to check the timing of the clicks."
- "Listen through `/path/to/song.flac` from start to finish in automatic windows and flag where the stereo image narrows."

You can also directly attach a file, but files that are too large will stop the turn on Hermes Desktop. Some clients that allow configurable attachment sizes (I tested Conduit) will allow you to directly attach large files.

## Requirements

- **Host:** Hermes Agent, interactive local chat (Hermes Desktop or a direct signed-in gateway client)
- **Model:** `gpt-6.3-astra` or `gpt-6.3-astra-900k` on the primary OpenAI Codex route, with `agent.audio_input_mode` set to `auto` (`text` strips tool audio too).
- **Dependencies:** NumPy importable in the Hermes Python environment, and FFmpeg with `fd` input protocol support (`ffmpeg -protocols`)

Tested with Hermes Agent 1.0.4 (`3158e0779add50282a6fa69e16e4eb2a26a9a623`) on macOS. It uses standard POSIX file checks and FFmpeg `fd` input, so it should work on Linux too (untested), but it will not work on Windows without rewriting the file-handling layer.

Confirmation prompts and active-turn checks rely on Hermes 1.0.4 internals. Re-test after upgrading Hermes. Other models, providers, headless jobs, and relayed dashboard sessions are not supported.

## Install

1. Review the code first; this is an in-process plugin. Stop the gateway while idle before changing plugins.
2. From the repository root, copy `audio_lens/` into your Hermes profile and enable it:

```sh
profile="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$profile/plugins" && mkdir "$profile/plugins/audio_lens" &&
  cp -R audio_lens/. "$profile/plugins/audio_lens/" &&
  hermes plugins enable audio_lens
```

3. Turn on **Allow native audio processing** in the plugin settings, or set `plugins.entries.audio_lens.settings.process_native_audio` to `true` in `config.yaml` (this switch enables the tool; it does not grant file access). Optionally copy `skills/audio-lens/` into `$profile/skills/` so Hermes knows when to use each mode and view.
4. Start the gateway, open a new chat, and verify `audio_lens_listen` and `audio_lens_forget` are available. Test on a non-sensitive recording first: try denying one prompt, then approve a short excerpt and verify the model's answer against the actual audio.

To disable it later, run `hermes plugins disable audio_lens`, restart the gateway when idle, and remove `skills/audio-lens/` if installed.

## Permissions and limits

- **Audio leaves your computer.** Approved excerpts go to the model provider, and Hermes chat history may retain, resend, omit, or route them to a fallback model. Pass a local file path rather than attaching the file whenever you only want to share an excerpt.
- **Explicit per-file consent.** Each unapproved file triggers an in-chat prompt to deny, allow once, or allow reuse for this conversation. Conversation grants cover only those exact unchanged files (verified by full-file SHA-256 hash), never folders or modified files. Approval follows your authenticated owner account across your signed-in interactive clients in that live chat; another eligible viewer on your account can answer prompts and use active grants.
- **Revoking access.** Call `audio_lens_forget` to clear conversation grants, enable `confirm_local` to prompt on every call, or increment `reset_generation` in settings to invalidate older grants. Revoking stops future reads; it cannot recall audio already sent to chat history.
- **Excluded contexts.** Relayed standalone dashboards, deployment tokens, internal terminals, automation, delegation, voice turns, and forked turns are refused. Changing viewers during approval or rendering cancels the request.
- **Supported files and safety checks.** Accepts WAV, AIFF/AIFC, FLAC, MP3, AAC, M4A, Ogg/Opus, and the first audio stream of supported video containers (dependent on your FFmpeg build, 25 s decoder timeout per source). Only regular, user-owned local files are allowed; symlinks, hard links, and executable files are refused.
- **Budgets and sizing.** Up to 4 mono outputs per call (for example, 4 mono files, 2 stereo Left/Right pairs, or 1 four-view inspection). Automatic windowing caps each call at 32 MiB combined PCM and 36 MiB per WAV, and stops aligned comparisons at the shortest file's end. Default turn budget is 8 calls and 600 aggregate seconds (charging the longer of original or playback duration across all views). Configurable in plugin settings (`excerpt_seconds`, `request_seconds`, `calls_per_turn`, `turn_seconds`, and frequency band edges).

## Tests

- Unit tests (needs NumPy, PyYAML, and FFmpeg): `python -B -m unittest discover -s tests`
- Offline Hermes 1.0.4 integration trial (no network or provider calls): see the isolated invocation at the top of `integration/native104_trial.py`.

## License

MIT License. See [LICENSE](LICENSE).
