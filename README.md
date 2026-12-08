# CueWire — research and engineering

**M9.6e · accepted development checkpoint · not a distribution release**

Foreground terminal soundboard and virtual microphone for Arch Linux,
PipeWire and Hyprland. Rust PCM mixer, optional bounded acoustic processor
F, temporary global gestures and six-tab operator workspace. No resident
service or autostart.

The research record is separate from current runtime. Unsuccessful approaches,
frozen offline references and measured counterexamples are preserved.

| Document | Purpose |
| --- | --- |
| [Research index](docs/research/README.md) | Evidence definitions and frozen history |
| [Decision register](docs/research/decision-register.md) | M1–M9: retained, rejected, unresolved approaches |
| [Current architecture](docs/research/current-architecture.md) | Actual F, PCM transport and mixer mathematics |
| [Provenance](docs/research/provenance.md) | External methods, dependencies and attribution |
| [Audit](docs/research/audit.md) | Reproducibility, evidence and release gates |
| [Historical index](docs/research/source-index.md) | Original experiment documents |
| [Lean 4.36 formalization](formal/README.md) | Exact arithmetic model and proof boundary |

## Pre-release source launcher

See [offline launch](docs/offline-launch.md) and [dependency/license review](docs/release-dependencies.md).

~~~bash
./run --library-dir /absolute/path/to/wavs
~~~

Explicit offline source preparation, host prerequisites required. New integration awaits workstation verification.

## Accepted runtime

Frozen code: [`7f01096f`](https://github.com/quendoris/cue-wire/commit/7f01096f86880304651712eede41e1f3b5add580).
On 2026-12-08 the operator supplied a screenshot: **217 Python tests passed
in 3.020 s**, successful incremental release build without visible warnings,
and reported that the live application works. Fresh build, full DSP audit,
independent physical holdout, clean installation and signed release remain
separate obligations.

Existing prepared workstation:

~~~bash
cargo test --locked --offline
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
cargo build --release --locked --offline
PYTHONDONTWRITEBYTECODE=1 python3 tools/cuewire_session.py \
  --run --workspace --hotkeys --pcm --normalize \
  --library-dir /absolute/path/to/wav-directory
~~~

Optional F requires an existing voice-lab environment and explicitly built
native bridge; see architecture/audit. Later omit the library flag if a valid
folder has been saved. Select the final CueWire Microphone in the game.
NumPad decimal stops the cue, Super+C terminates the owned hotkey scope.

Main was fast-forwarded preserving all 936 commits relative to its old head.
Original docs remain in place. [Frozen historical README](https://github.com/quendoris/cue-wire/blob/7f01096f86880304651712eede41e1f3b5add580/README.md).
No new private audio, event traces or profiles belong in public artifacts.
MIT source license: [LICENSE](LICENSE); third-party rights are separate.
The [formal transport milestone](docs/research/formal-closure.md) is accepted:
110 theorem declarations with empty transitive axiom sets on Lean 4.36.0,
covering the stated arithmetic, successful-prefix coordinate and ring-memory
models. This is not whole-program or acoustic-quality verification.
Public presentation and release packaging remain deferred pending audit.
