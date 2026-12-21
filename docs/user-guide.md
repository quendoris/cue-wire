# CueWire — from first launch to first sound

[Русский](user-guide.ru.md) · [Home](../README.md)

CueWire lets you speak into your microphone while sending music, memes or other sounds to voice chat. It runs in a terminal, but its tabs and tracks can be selected with a mouse. You do not need to know Rust, C, Python or PipeWire internals to use it.

## 1. System requirements

Earlier builds were exercised on Arch Linux x86-64 with Hyprland, PipeWire, WirePlumber and a user systemd manager. Hyprland must support temporary Lua bindings. Windows, macOS and other desktop environments have not been verified. Before starting, make sure your microphone and playback device work.

Building and running from a checkout requires Git, Python, Bash, Cargo/rustc, a C compiler, pkg-config, FFmpeg, PipeWire (including CLI tools and libpipewire headers), WirePlumber and coreutils. Use Python 3.11 or newer with the standard library. See [offline-launch.md](offline-launch.md) for the exact requirements and pins. Lean, neural models and Pillow are not required for ordinary playback. Install any missing system packages yourself; CueWire does not invoke the system package manager.

## 2. Get CueWire

Use Git to check out the tagged version.

```bash
git clone --branch v0.2.0 https://github.com/quendoris/cue-wire.git
cd cue-wire
```

The first command downloads the source. The second changes your terminal’s working directory to `cue-wire`. See [release verification](research/source-release.md) for the signature and checksums. If using a downloaded source archive instead, extract it and open a terminal in the directory containing `run`. Use that directory for the remaining commands unless a step says otherwise.

Check Python:

```bash
python3 --version
```

The default microphone processor runs inside the C PipeWire bridge. It needs no NumPy, SciPy or virtual environment. The Python implementation remains available for [comparison](research/native-startup.md).

## 3. Prepare sounds

You can use your own audio files. If you would rather try the supplied demo signals first, create a separate folder:

```bash
mkdir "$HOME/CueWire-sounds"
python3 tools/cuewire_demo_tracks.py "$HOME/CueWire-sounds"
```

If the folder already exists, choose another empty folder or use an existing audio library. The generator does not overwrite files. It produces Pulse, Harmonics and Sweep, with original files in different formats retained in `sources/`.

Use WAV, MP3, FLAC, M4A, AAC, Ogg, Opus, WMA or other [listed extensions](../src/audio_extensions.txt) with a compatible local FFmpeg decoder. Loudness analysis requires at least 400 ms of measurable signal. An empty folder works too.

Copy a file into the selected folder while CueWire runs. Closing the writer or moving the file into place updates Bindings. Wait for Ready and assign a key. Import never starts playback. Subdirectories, hidden files, symlinks and playlists are ignored. Opening a directory is limited to 512 entries.

## 4. First launch

```bash
./run --prepare
./run --library-dir "$HOME/CueWire-sounds"
```

Replace the path with your own and keep the terminal open. Prepare a clean Git checkout once per revision. Later `./run` launches verify existing artifacts. Use `./run --prepare --refresh` after updating the source. For an archive without Git, `./run --bootstrap --library-dir "$HOME/CueWire-sounds"` creates a temporary build on each launch.

Cached track measurements are available immediately. Missing measurements run one at a time after the first frame, starting with saved bindings. A group activates when all its tracks are ready. During DSP delays the microphone can briefly carry uncorrected speech.

After the first frame, `.audit/last-startup.json` records `elapsed_ms` from the start of `./run` through the first terminal flush. The `offsets_ms` values are cumulative milestones. See [startup timing](research/native-startup.md).

![Overview — initial workspace](assets/screenshots/01-overview.png)

**What to check:** LIVE, engine availability and Socket status. Not all Overview checks run automatically; SKIP means that a check has not been performed.

Six tabs appear across the top. Tab switches forward, Shift+Tab backward. You can also click tab names. Arrow keys work inside the active tab. Enter opens the command dock when not editing; Esc collapses it or cancels current input.

## 5. Assign your first key

Open **Bindings**. Folders are on the left and tracks on the right. Click Directory to change the path, or press `d` for manual entry and Enter to confirm. If wl-paste is available, clicking Directory may paste the clipboard path.

![Bindings before assignment](assets/screenshots/03-bindings.png)

1. Click a track or select it using arrows and Space.
2. Press a physical NumPad key, for example 1 (not the number row). For a double press, tap the key twice before confirming.
3. Make sure `Sequence` matches your intended keys, then press Enter. A new file may need preparation; wait for it to finish. The UI may complete the assignment automatically or prompt you to confirm again.
4. Wait for `Active / saved`. Once out of assignment mode, use the recorded gesture to play the sound. The default stop key is NumPad decimal.

![Two tracks selected for one gesture](assets/screenshots/04-assignment.png)

In this example Pulse and Sweep are selected; `Sequence: KP_1` assigns one key to the group. Selecting multiple files is optional. A single-key binding cannot also be the first key of a longer gesture. If the keys conflict, choose an unused gesture or remove the existing binding.

![Active saved sound groups](assets/screenshots/04a-assigned.png)

`+1` by a name means another track belongs to the group. Select the entire group to replace or remove it. Delete (outside a text field) removes the binding, not the audio files. The same `Active / saved` status confirms the change. New files may require preparation, and old RUN entries can remain until restart.

![Restored assignments after restart](assets/screenshots/04b-restored.png)

After saving the folder and bindings, `./run` is normally sufficient. The `binds --free` command opens the expanded assignment mode. Super+C remains protected. If a key is already used by the desktop, resolve the conflict explicitly rather than overwriting system bindings.

## 6. Connect a game or voice chat

Open **Devices**; the Virtual source entry identifies the microphone to select.

![Audio node names in Devices](assets/screenshots/02-devices.png)

In the game's or chat application's microphone settings, select CueWire's virtual microphone. Do not select the physical microphone or intermediate F source (`cuewire-m91-e-source`). Node names differ between sessions; use the current Virtual source entry. CueWire does not change the system default microphone.

Try the game’s built-in microphone test. Say a few words and trigger the assigned sound. If the test plays back both signals, setup is complete. Restart CueWire after changing hardware; streams are not moved automatically.

## 7. Library and mixer

![Prepared tracks in Library](assets/screenshots/05-library.png)

Library shows prepared RUN entries and available files. Slot changes here may be staged for the next launch; use Bindings for ordinary gestures. A prepared slot number is not necessarily the NumPad key.

![Mixer controls and current cue](assets/screenshots/06-mixer.png)

In Mixer, Up/Down selects a control and Left/Right changes its target by five percentage points.

| Control | What it changes |
| --- | --- |
| Voice | Voice level in the sent signal |
| Music local | Music level you hear |
| Music send | Music level other people receive |
| Master send | Overall sent level |

Set Music send to a moderate level at first, then use the game’s microphone test to find a balance. Normalization is calculated during track preparation and does not guarantee that all recordings will sound equally loud.

## 8. Inspect real graphs

Press Enter to open the command dock, type `meters on` and confirm. CueWire switches to Diagnostics. Try speaking into the microphone while playing a sound.

![Voice and virtual output](assets/screenshots/07-diagnostics-voice.png)

Red is the voice send branch, blue is music send, and gold is the measured actual virtual microphone output. Purple represents visually overlapping voice and music branches.

![Voice and music together](assets/screenshots/09-diagnostics-mixed.png)

RMS is the root-mean-square level; PK is the peak level. Both are expressed in dBFS, relative to digital full scale. These plots show envelopes, not calibrated oscilloscope traces, and cannot establish latency or noise suppression quality. Stop measurement with `meters off`; Esc collapses the dock. No audio files are recorded by the meters.

## 9. Exit

Use Ctrl+C in the terminal for normal exit. After temporary hotkeys have been registered, Super+C terminates CueWire’s managed process group (systemd scope). This is CueWire’s temporary binding, not a universal desktop shortcut.

Closing the terminal through a compositor binding such as Super+Shift+C can interrupt cleanup. Run `./run` again. CueWire checks for stale control sockets and temporary bindings after the session ends. It refuses to take over a live session. Prepared binaries and profiles persist. Check the scope from the project directory.

```bash
bash tools/cuewire_scope.sh check
```

Expect `INACTIVE`. If cleanup is unverified, do not manually remove a potentially active runtime directory.

## 10. Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing host prerequisites | Missing programs in the message and [requirements](offline-launch.md) |
| Socket in use | Check the scope as above. Never unlink the socket by hand |
| Playback pauses | Exit normally and check [.audit/last-playback.json](research/native-startup.md#playback-under-load) for music underruns and output delays |
| Slow startup | Compare the milestones in `.audit/last-startup.json`. The explicit `--bootstrap` mode rebuilds each time |
| No cues configured | Select an existing audio folder using `--library-dir` |
| Gesture cannot be assigned | Physical NumPad, unused gesture, no prefix or desktop conflict |
| Voice but no music | Active cue, Music send and Master send |
| No sound in the game | Virtual source in Devices, game input, microphone test and meters on |
| Cleanup unverified | Check scope; do not delete active files |

Report the exact error, system version and `git rev-parse HEAD`. Do not publish private profiles, voice recordings or the whole `.audit` directory.

## 11. Uninstall

Exit CueWire and check that its scope is inactive. Keep a backup of any assignments, research or screenshots in `.audit` that you want to preserve. Then delete the downloaded CueWire directory using your file manager. A separate sounds folder stays on disk. Leave separately installed system packages alone unless you have checked that other programs do not need them.

Acoustic preprocessing is experimental. Test your microphone and playback levels with your own devices. [Research documentation](research/README.md) explains what has actually been proved and tested.
