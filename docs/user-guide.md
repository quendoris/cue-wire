# CueWire — user guide

[Русский](user-guide.ru.md) · [Home](../README.md)

CueWire lets you send speech and assigned sounds through a virtual
microphone. Its terminal workspace supports both keyboard and mouse.

## 1. Prepare the application

The supported source-launch target is Arch Linux x86-64 with PipeWire,
WirePlumber, a Hyprland session with Lua dynamic bindings, and a user
systemd manager. Python 3.14 is the current wheel-pack target. FFmpeg,
Rust/C build tools and development headers are required.
See [exact prerequisites](offline-launch.md).

Open a terminal in the CueWire repository and choose an existing folder
with at least one WAV file. The current library scans WAV files at the
selected directory's top level, not every audio format recursively.
For example, convert your own FLAC file without overwriting an existing WAV:

```bash
ffmpeg -n -i "$HOME/Music/example.flac" -ar 48000 -ac 2 -c:a pcm_s16le "$HOME/Music/example.wav"
```

If the pinned Python packages are missing and no local wheel pack exists,
explicitly prepare it once (network access is required for this command):

```bash
python3 tools/prepare_release_wheels.py
```

## 2. Start

```bash
./run --library-dir "$HOME/Music"
```

Use your actual music folder. CueWire prepares its native components and
opens the workspace. It does not install system packages or change the
default microphone. You can explicitly reuse a compatible interpreter
with `--acoustic-python /absolute/path/to/python`.
After saving a valid folder and bindings, `./run` is normally enough.

## 3. Assign a sound

1. Open **Bindings** with a mouse click or Tab.
2. Select a track with a click, or arrows and Space. Select several tracks to assign a group.
3. Press a NumPad key. For a double press, capture the same key twice before confirming.
4. Press Enter. If preparation is needed, wait for the ready status and confirm again.
5. Check for `Active / saved`.

For additional chords, open the command dock and enter `binds --free`.
Conflicting gestures and single-key prefixes of other gestures are rejected.
Super+C is reserved. To unbind, select every track in the group and press
Delete or click [Unbind]. The files are not deleted; restart to remove
already prepared old entries from the RUN list. Click Directory to open
the path field (clipboard paste when wl-paste is available), or press d
for manual entry; Enter confirms, Esc cancels.

## 4. Use it in a game

Choose CueWire's final virtual microphone in the game's voice settings,
not the physical microphone or intermediate F source. Devices displays
the actual node names. Use the game's voice test. Default devices remain
unchanged. Restart when changing hardware; no automatic migration.
Use your assigned gesture to toggle playback. NumPad decimal is the
default stop key.

## 5. Workspace

| Tab | Purpose |
| --- | --- |
| Overview | Runtime and connection status |
| Devices | Audio device and virtual source names |
| Bindings | Track and gesture assignments |
| Library | Prepared tracks; slot changes may require restart |
| Mixer | Independent voice, local music, sent music and master send |
| Diagnostics | Real live measurements |

In Mixer, Up/Down selects the channel and Left/Right adjusts its target
by five percentage points. Music local controls listening; Music send
controls music sent to the virtual microphone. Voice controls the voice
branch, Master send controls the final send.

Open the command dock with Enter, type `meters on` and confirm.
Red is the voice send branch, blue the music send branch and gold the
measured virtual output. These are envelope visualizations, not calibrated
time-domain oscilloscope traces. Use `meters off` to stop measuring and
Esc to collapse the command dock.

## 6. Exit and troubleshooting

Super+C terminates the managed scope, including preparation after
temporary hotkey registration. Ctrl+C in the terminal exits normally.
The private runtime is removed after verified scope inactivity;
saved bindings and folder remain. If cleanup is unverified, inspect with:

```bash
bash tools/cuewire_scope.sh check
```

Do not delete a potentially live runtime directory. For missing host
tools, consult [prerequisites](offline-launch.md); for missing pinned
Python packages, prepare the wheel pack or use a compatible interpreter.
Resolve hotkey conflicts explicitly. If no cues are configured, select
an existing WAV directory. For missing game audio, check the virtual
source selection, Music send, Master send and live meters.

Report the error, system version and `git rev-parse HEAD`, not private
profiles, voice recordings or an entire .audit directory. F is not a
guaranteed acoustic echo canceller. Universal compatibility and measured
end-to-end latency are not established.

[Research documentation](research/README.md).
