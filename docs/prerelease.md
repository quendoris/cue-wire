# CueWire — pre-release preview

**Quendoris / M9.6c · development branch · not a published release**

CueWire is a terminal-first virtual microphone and soundboard for Arch Linux,
PipeWire and Hyprland. It is manually launched in a foreground-owned session.
Select the CueWire virtual microphone in the game; microphone speech and
chosen WAV cues are mixed, and music can also be monitored locally.

## Highlights

- Six-tab workspace: Overview, Devices, Bindings, Library, Mixer, Diagnostics.
- WAV library preparation (up to 512 tracks); named music objects and random groups.
- Global NumPad single presses, ordered pairs and double presses, with protected
  decimal stop. Shared-prefix singles wait up to 400 ms.
- Explicit normalized PCM transport, independent gain controls and optional
  experimental F acoustic preprocessing (requires the locally validated bridge).
- Confirmed bindings and chosen folder restored on manual restart.
- Directory clipboard paste in M9.6c: left-click, review, Enter to confirm.
- Super+C emergency scoped termination; no permanent hotkey configuration,
  daemon or autostart intended.

## Install / verify on the development workstation

Requires Rust/Cargo, Python 3, working PipeWire/WirePlumber, systemd user scopes,
Lua-capable Hyprland for dynamic hotkeys, and FFmpeg for normalized preparation.
Optional clipboard insertion uses wl-paste from wl-clipboard.
The F experiment additionally requires the existing voice-lab environment
and tested native bridge. These local artifacts are not included in a
distributable release.

```bash
git switch feature/m7-terminal-interface
git pull --ff-only
cargo test --locked --offline
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
cargo build --release --locked --offline
```

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tools/cuewire_session.py \
  --run --workspace --hotkeys --pcm --normalize \
  --library-dir /data/sounds
```

For the author's existing F setup, append
`--acoustic --acoustic-python "$HOME/.venvs/cuewire-voice-lab/bin/python" --acoustic-bridge .audit/m9-native/pw-deadline-live-v3`.
Use a real absolute WAV directory. On later starts omit --library-dir
to restore the saved folder. No system defaults are intentionally changed.

## Screenshots

Capture real running UI after acceptance; do not substitute a demo frame
for a live screenshot. Suggested filenames in docs/screenshots:
overview.png, bindings.png, library.png, mixer.png, diagnostics.png.
An M9.6b live Bindings screenshot exists in the author's session;
M9.6c screenshots must be captured after the clipboard change is tested.
Do not expose device identifiers, private paths or personal audio metadata
in publicly distributed images without reviewing them first.

## Release gates

- [ ] All Rust and Python tests pass; release build has no warnings.
- [ ] Clipboard valid path / invalid text / empty clipboard / no wl-paste /
  Esc / Enter; spaces and Cyrillic; no directory or profile change on cancel.
- [ ] Single, double, ordered pairs; shared-prefix delay; decimal stop during
  pending sequence; no unwanted cue during capture.
- [ ] Restart restores confirmed bindings and directory after Super+C.
- [ ] Steam/game receives speech and selected cue; local monitor plays cue only;
  independent gains and F input evaluated on hardware.
- [ ] Normal exit and Super+C during playback and preparation leave no owned
  processes, nodes, temporary binds or socket; default devices unchanged.
- [ ] Fresh environment installation validated; optional F dependencies
  documented or packaged; missing tools fail clearly.
- [ ] Review license, third-party notices and privacy; exclude .audit,
  user audio, private profiles and unreviewed screenshots from release.
- [ ] Record exact commit, toolchain and test results; signed tag and SHA-256
  manifest for distribution artifacts; verify signatures independently.
- [ ] Review final README and real screenshots before publishing.

## Evidence and limitations

M9.6a: author reported 204 Python tests passing, successful release build,
live workspace and no remaining matching processes after exit.
M9.6b: author reported working bindings and state restoration;
the live Bindings screenshot shows a double-key assignment and Active / saved.
This is one workstation, not a compatibility or latency certification.
M9.6c automated/physical checks, clean installation, public packaging and
release signature are pending. No release tag or publication is implied.
