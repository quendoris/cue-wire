# CueWire

**Your voice. Your sounds. One virtual microphone.**

A foreground terminal soundboard and virtual microphone for Linux,
built for PipeWire and Hyprland. Play assigned sounds while speaking in
a game or voice application, adjust independent mixer levels, and inspect
the real output in a six-tab terminal workspace.

**M9.6e · source-launch preview · MIT**

## Quick start

On a compatible Arch Linux / Hyprland workstation with the required
host tools, obtain the repository and open its directory in a terminal.
Use an existing folder containing at least one WAV file.

```bash
./run --library-dir /absolute/path/to/wavs
```

Replace the example path with your actual folder. If the pinned NumPy
and SciPy versions are unavailable, prepare the local wheel pack once
with `python3 tools/prepare_release_wheels.py` (explicit network access),
then repeat the launch. See [requirements and preparation](docs/offline-launch.md)
for exact versions and system prerequisites.

In CueWire, open **Bindings**, select a track, press a NumPad key and
confirm with Enter. Choose the CueWire virtual microphone in your game.
Press the assigned key to play or toggle the cue. NumPad decimal stops
playback; Super+C closes the managed session.

[Read the step-by-step user guide](docs/user-guide.md) ·
[Русская инструкция](docs/user-guide.ru.md)

## What it does

- Assign one or several prepared WAV tracks to a single key or a
  two-key gesture; save bindings and the selected music directory.
- Adjust voice, local music, sent music and master send independently.
- Measure music loudness on preparation and use a fixed per-track gain.
- Inspect live voice, music and actual virtual microphone output.
- Run the F acoustic preprocessing path with a native PCM transport.
- Start explicitly, without a resident CueWire service or autostart.

The source launcher builds Rust and C offline and uses either a compatible
existing Python or a verified local wheel pack in a temporary private
environment. It does not install system packages or change default audio
devices. Host tools and a compatible compositor are still required.

## Project and research

The native transport's mathematical model has 110 theorem declarations
accepted by Lean 4.36.0 with empty transitive axiom sets. The scripted
workstation audit returned zero. This is not a proof of the whole program,
floating-point DSP, acoustic quality or real-time OS scheduling.

| Document | Purpose |
| --- | --- |
| [Research index](docs/research/README.md) | History and primary evidence |
| [Decision register](docs/research/decision-register.md) | Retained and rejected approaches |
| [Architecture](docs/research/current-architecture.md) | Implemented DSP and audio transport |
| [Formal contracts](formal/README.md) | Proof sources and scope |
| [Audit](docs/research/audit.md) | Evidence, limits and release gates |
| [Dependencies and licenses](docs/release-dependencies.md) | Host and third-party obligations |
| [Publication capture](docs/publication-capture.md) | Real 4K Canvas export |
| [Source launch acceptance](docs/research/source-launch-evidence.md) | Operator results |

Accepted runtime checkpoint: [7f01096f](https://github.com/quendoris/cue-wire/commit/7f01096f86880304651712eede41e1f3b5add580).
Historical research is retained, not included as a runtime requirement.

## Status

Source launch and private wheel fallback were exercised successfully on
the operator workstation. This is not yet a signed standalone binary
distribution. Clean independent installation, cancellation matrix and
artifact-level license/integrity review remain release gates.

[MIT License](LICENSE). Third-party components retain their own licenses.
