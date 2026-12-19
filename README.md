![CUEWIRE — Quendoris / audio](docs/assets/cover.svg)

**Your voice. Your sounds. One virtual microphone.**

[Русский](README.ru.md) · [User guide](docs/user-guide.md) · [Research](docs/research/README.md) · [Engineering story](https://quendoris.github.io/cue-wire/)

**Linux · Rust · C · Python · MIT**

*Cover derived from a real CueWire graph. [Original 4K frame](docs/assets/screenshots/00-preview.png) · [Design provenance](docs/assets/design/README.md).*

## One microphone, two sources

CueWire is a terminal soundboard and virtual microphone for Linux. Trigger music or short sound effects from the numeric keypad while you speak. Your game receives both signals through one virtual input, with separate volume controls for local listening and voice chat.

The project began with a nuisance: playing music in voice chat without disrupting the microphone, then having to untangle the audio processes on exit. That led to a native PCM mixer, a six-tab workspace and an experimental acoustic preprocessing module. CueWire runs in the foreground and owns the processes it starts.

## Start here

M9.6e has been tested on Arch Linux x86-64 with Hyprland (dynamic Lua bindings), PipeWire, WirePlumber and a user systemd manager. This is a source distribution; a standalone binary distribution is not available.

Install the [host prerequisites](docs/offline-launch.md). Prepare a clean Git checkout once and select a local audio directory. The directory can be empty.

```bash
./run --prepare
./run --library-dir "$HOME/Music"
```

Use `./run` on subsequent launches and `./run --prepare --refresh` after updating the source. If necessary, obtain the local NumPy and SciPy pack ahead of time with `python3 tools/prepare_release_wheels.py`. Source archives without Git metadata can use `./run --bootstrap --library-dir "$HOME/Music"` for a temporary build.

Copy or move audio into the open directory. CueWire lists the new track and measures its loudness. Assign keys manually. See the [illustrated guide](docs/user-guide.md) and [M9.8 notes](docs/research/M9.8-runtime.md).

## The workspace

### Sounds at your fingertips

![Saved sound groups in the Bindings tab](docs/assets/screenshots/04b-restored.png)

Choose a track or group, record a single key or a two-press gesture, then confirm with Enter. CueWire remembers the bindings and music directory. By default, the decimal key on the numeric keypad stops playback.

### Separate listening and send levels

![Live mixer with a prepared cue playing](docs/assets/screenshots/06-mixer.png)

The mixer has four controls: voice, music in your headphones or speakers, music sent to voice chat and the overall send level. Track preparation measures loudness and calculates a fixed gain for each file.

### See what reaches the virtual microphone

![Live Diagnostics with voice, music and measured output](docs/assets/screenshots/10-diagnostics-reserve.png)

*Original live Canvas export, 3840 × 2160.*

Red shows the voice branch, blue the music branch and the gold contour the measured virtual microphone output. The plots show envelopes rather than calibrated oscilloscope traces. To enable the meters, open the command dock and enter `meters on`.

### No resident CueWire service

Press Ctrl+C in the terminal for a normal exit. Once temporary hotkeys are registered, Super+C terminates the managed CueWire scope. The launcher reuses compatible Python packages or installs verified local wheels into a private temporary environment. Native components build offline; system packages and default audio devices remain untouched. Session files are removed only after the scope is confirmed inactive.

## Under the surface

Rust and C handle PCM transport and mixing. Python handles the interface, process management and spectral processing. For the transport model, Lean 4.36.0 accepted **110 theorems with empty transitive axiom sets**. The scripted audit on the author’s workstation returned exit code 0. These proofs concern the transport model; they do not verify the entire program, floating-point DSP or acoustic quality.

| Explore | What you will find |
| --- | --- |
| [User guide](docs/user-guide.md) / [Русский](docs/user-guide.ru.md) | Setup and everyday use |
| [Offline launch](docs/offline-launch.md) | Exact host requirements and private wheel fallback |
| [Research index](docs/research/README.md) | Experiment history and evidence |
| [Architecture](docs/research/current-architecture.md) | Implemented audio path |
| [Formal contracts](formal/README.md) | Proofs and their boundaries |
| [Audit](docs/research/audit.md) | Reproducibility and open gates |
| [Dependencies and licenses](docs/release-dependencies.md) | Third-party obligations |
| [Capture provenance](docs/assets/README.md) | Original 4K frames and hashes |

**Release status:** the author reports successful clean-checkout acceptance on the existing Arch workstation, including private wheel installation and cancellation checks. See the [acceptance record](docs/research/clean-install-evidence.md) and [source distribution review](docs/research/release-review.md). An independent clean operating system and a wheel-inclusive distribution are not validated. The F acoustic module is experimental: universal echo cancellation has not been demonstrated, and end-to-end latency has not been established.

[MIT License](LICENSE) · Third-party components retain their own licenses.
