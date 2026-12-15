# Hermes Audio Lens

Listen to a specific moment in a local recording, compare two takes, or inspect what changes between the center and sides of a stereo file. Audio Lens prepares excerpts for the audio-capable model in your Hermes conversation. It does not record your microphone, operate a DAW or require a Hermes core patch.

**Version 0.5.2 · macOS · stock Hermes Agent 1.0.4 · GPT-6.3 Astra via OpenAI Codex.** Independent community plug-in. The plug-in ID `mix_listener`, optional `mix-listener` skill and tools `mix_listen` and `mix_forget` retain their existing names for compatibility.

**Audio leaves your computer.** Use a non-sensitive recording first. Give the chat a local path instead of attaching the file if you only want to submit an excerpt. The model provider receives audio, and Hermes history may retain it, resend it or route it to a fallback. Revoking access cannot recall earlier submissions.

## Try it

Replace the paths with absolute paths on the machine running Hermes:

- “Listen to `/path/to/interview.wav` from 00:42 to 00:56. What changes in the room sound when the speaker stops?”
- “Compare the first ten seconds of `/path/to/A.flac` and `/path/to/B.flac`. Which has the sharper attack?”
- “Listen to `/path/to/field.wav` between 12 and 18 seconds. Compare left and right, then slow it down to check the timing of the clicks.”

## Install on a fresh profile

1. Review the code before installing: this is an in-process plug-in. Check that NumPy imports in the Hermes Python environment and that a trusted FFmpeg with the `fd` input protocol is available to Hermes (`ffmpeg -protocols`). Use a supported interactive client. Leave `agent.audio_input_mode` on `auto` with audio-capable model metadata; `text` strips audio.
2. When the gateway is idle, stop it before changing plug-ins. From the repository root, copy the directory into the intended profile. The example stops if an installation already exists. For upgrades, back up the existing directory, settings and any customized skill; do not overlay old files.

```sh
profile="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$profile/plugins" && mkdir "$profile/plugins/mix_listener" &&
  cp -R mix_listener/. "$profile/plugins/mix_listener/" &&
  hermes plugins enable mix_listener
```

3. Enable **Allow native audio processing** in the plug-in settings, or set `plugins.entries.mix_listener.settings.process_native_audio` to `true` in that profile's `config.yaml`, preserving other settings. The switch alone grants no file access. Optionally copy `skills/mix-listener/` into the profile’s `skills/` directory if no copy exists.
4. Start the gateway and open a new chat. Check that `mix_listen` and `mix_forget` are available. Try denying a request, then in a new turn approve a short passage of a non-sensitive test recording with a known sound. Verify the answer against the recording, not just a tool success message.

To disable, run `hermes plugins disable mix_listener` for that profile and restart the gateway when idle. Remove the optional skill separately if installed.

## Compatibility

Target: stock Hermes Agent v1.0.4 (`3158e0779add50282a6fa69e16e4eb2a26a9a623`), interactive local chat, GPT-6.3 Astra on OpenAI Codex Responses. No core patch, auxiliary model, separate CLI conversation or Files upload. Registration uses the plugin tool interface. Interactive confirmation and active-turn checks depend on version-specific Hermes internals; re-test when upgrading. This is not a general guarantee for other clients, headless jobs, hosted plugins or models.

## Listening

- Give the chat the absolute path of an accessible local file and ask for a specific musical passage. Example: “Compare the two aligned chorus bounces from 1:12 to 1:32. Check the vocal in mono, then the stereo image.”
- Deny, allow the requested pass, or allow reuse of the same recording in this conversation. Reuse is not folder access. New versions and different chats require fresh consent. Grants are temporary; a restart or context change can require confirmation again. `confirm_local` requests a prompt every time. `mix_forget` clears this conversation's plugin grants. Increasing `reset_generation` invalidates previous grants on subsequent use.
- Approval governs the plugin's preparation of new results. It does not erase history or prevent the host from replaying earlier inputs. The stock host can send a fresh attachment in full before any plugin prompt, even if the accompanying text specifies an excerpt. It may also retain, retry, omit, or pass audio to a fallback. Do not use sensitive material if that is unacceptable. Skip sending the attachment when sharing a selected passage only.
- Use `mix_listen` on the original source for critical work. Stock 1.0.4 can convert FLAC, other formats and WAVs over 36 MiB to mono MP3 for its own attachment preview. The plugin provides uncompressed 48 kHz PCM16 monitoring copies, not bit-identical masters. It cannot restore detail lost in the original recording or establish what frequencies the model perceives.
- Compare aligned sources in the same call for shared protective gain. This does not loudness-match them. `mono` is the normal view. `left_right`, `mid_side` and `all` send separate mono perspectives. Mid = (L+R)/2 and Side = (L−R)/2. Stereo inspection is not proof of native binaural hearing. Use `half_speed`, `double_speed`, `high_band`, `high_shift` or `focus` for diagnostics; follow the returned time and frequency mapping.
- For whole-song coverage use automatic windows and follow the continuation in original seconds. Request explicit ranges for shorter questions. Track each version and view separately and report unexamined spans. The plugin cannot force Hermes to retain all windows. If any comparison member is missing, do not infer the result or retry automatically. A completed request does not prove the sounds were heard.

## Limits and controls

- Approve only in a chat you control. Hermes treats its signed-in clients as one owner. Permission belongs to that owner in this profile and conversation, not to an individual device. Another eligible viewer can see the file names in the prompt, answer it, and use a conversation grant. Do not share your login or session with anyone you would not trust to do this. A file path still refers to the computer running Hermes, even when the request comes from a phone.
- The plugin checks the gateway's authenticated owner and every attached viewer, not the name the app reports. Eligible connections include local native Desktop and direct host-scoped `basic`, `nous` or `self-hosted` sign-ins with interactive operator access. Stock 1.0.4’s standalone dashboard relay hides whether the original client signed in or used a deployment token. Relayed sessions, token-only access and internal terminals are therefore excluded, even alongside an eligible viewer. A direct gateway dashboard login is different from a standalone relay.
- The gateway records the submitting owner, not which device submitted. Marked automation, delegation, voice and forked turns are excluded. A program using your credentials to submit an ordinary interactive prompt can look like you. Only share this gateway with clients you trust. Denial prevents more listens in that turn.
- The tool takes `sources` in comparison order (absolute paths), optional `start` and `duration` in original seconds, `view`, `mode` and optionally `focus` in Hz. Conversation approval applies to all listed unchanged recordings, including later windows and transforms. `mix_forget` takes no arguments. The full source is read locally for verification, not just the requested window. Use downloaded, user-owned regular files without symlinks, hard links or executable permissions. Leave temporary space for the full batch plus processing headroom.
- Inputs include WAV, AIFF/AIFC, FLAC, MP3, AAC, M4A, Ogg/Opus and the first audio stream of supported video containers. Decoder support depends on the local FFmpeg build. Codec delay or padding can affect matching. The per-source decoder timeout is 25 seconds. The tool reads files, not social media URLs or live tracks.
- Up to four mono outputs: four mono sources, two Left/Right pairs or one four-view inspection. Automatic sizing limits the combined PCM to 32 MiB and each WAV to 36 MiB. Slower playback, positive saved limits and remaining turn allowance can shorten a window. For automatic comparisons the first ending determines the common interval; follow the next-start label for any remaining sources. Explicit overruns are refused, not silently trimmed.
- The default plugin allowance is eight calls and 600 aggregate seconds per turn. Charge the longer of input and playback times across all views. A failed request can consume a call. These limits do not include the host's earlier audio or its attachment previews. Old attachment deferral and clip-library controls do not govern native Hermes.

Grant memory belongs to the live chat. Changing screens or reconnecting **between** requests can preserve a grant; changing viewers during approval or processing stops that request. A remounted chat, gateway restart, different profile, model or physical transcript requires fresh approval. Pending work can restrict the choice to one use. A random suffix on an approval choice ties it to that prompt; choose the displayed option, not a copied answer.

## Verification boundary

Run `python -B -m unittest discover -s tests` with NumPy, PyYAML and FFmpeg in a disposable environment. For the real tool and Codex preflight check, use the fresh-home invocation at the top of `integration/native104_trial.py` against the exact stock revision, with a two-minute timeout. The integration uses real stock batch and single-question callbacks with simulated Desktop and Conduit-style viewers, session data and user input. It checks handoffs, simultaneous viewers, replacement, revocation, fallback and transcript rotation, comparisons and omission under history pressure. It does not contact a provider or verify a physical client. No test establishes that stock retry or history retention can be disabled by this plugin.

For live acceptance, use nonprivate test audio. First ask for a short passage from Desktop and grant conversation access. Switch to Conduit on Mac, then iPhone, and request another passage from the same file. Repeat with both screens connected. Revoke from one client and confirm a fresh prompt on the other. Test a new file with one-time approval from Conduit and verify a second request prompts again. A successful ordinary chat form does not establish listening approval or audio delivery.

## Rights

All rights reserved. This public source snapshot does not grant an additional license for reuse, modification or redistribution.
