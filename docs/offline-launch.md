# Offline foreground launch on Arch and Hyprland

Install the host dependencies before preparation. These are Git, Python 3.11 or newer,
Bash, Hyprland with dynamic Lua bindings, a systemd user manager, PipeWire,
WirePlumber, FFmpeg with the fd input protocol, coreutils, Cargo/rustc,
a C compiler and pkg-config with libpipewire-0.3 development metadata.
The launcher never installs system packages or changes device defaults.

Use a clean checkout. The live DSP runs on a C worker thread in the PipeWire bridge. The UI and supervisor use the Python standard library. Normal preparation and launch need no scientific Python packages, pip, wheel downloads or venv.

    ./run --prepare
    ./run --library-dir "$HOME/Music"

Subsequent launches use `./run`. Preparation builds the locked offline Rust
engine and C bridge and records executable SHA-256 values in
`.audit/prepared-runtime/manifest.json`. This explicit build is separate
from the audio session. Use Ctrl+C to cancel preparation.

A normal launch verifies the Git revision, tracked files, manifest and
executable hashes before entering the managed foreground session. It never
builds or invokes pip. After a source update or incomplete build, use
`./run --prepare --refresh` to build the native path. The previous
private runtime directory is retained under `.audit/prepared-runtime-old-*`.
The engine in `target/release` is rebuilt in place.

An unpacked source archive without Git metadata can use
`./run --bootstrap --library-dir "$HOME/Music"`. This explicit mode repeats
the build inside the managed scope and removes its temporary directory
after verified shutdown. It remains available for isolated install tests.

See [startup timing and the native DSP comparison](research/native-startup.md).

## Optional Python reference path

For an existing laboratory interpreter use
`./run --prepare --refresh --acoustic-python "$HOME/.venvs/cuewire-voice-lab/bin/python"`.
Only explicit reference options select this path. A leftover wheels directory
has no effect on a default preparation. Run `./run --prepare --refresh` without
reference options to return to native DSP.

Pins initially mirror the historical research requirements (numpy 2.3.5,
scipy 1.17.0). The operator's successful workstation audit reported these exact versions. A compatible explicit interpreter wins; otherwise host interpreter
is checked, then optional local wheels. No silent RAW downgrade.
If no compatible interpreter or reviewed local wheels exist, fail with
instructions. Pillow/fonts are optional capture dependencies; Lean, test
tools and historical neural models are not runtime requirements.

For offline reference mode pass `--wheelhouse /absolute/directory` or use
`--force-private-python` with the reviewed pack in `release/wheels`.
Manifest shape: two entries numpy and scipy, each with filename and sha256.
Manifest itself must be authenticated with release contents; a self-supplied
digest is not proof of upstream provenance. Only direct local wheel URLs
with exact hashes are passed to pip, --no-index --no-deps --require-hashes,
no source builds or cache. Host pip with --python support is needed only
for this path; a private venv without pip is created under the chosen runtime directory.
The committed initial wheel lock is specific to CPython 3.14, Linux x86_64, glibc. It records the exact SHA-256 values from the upstream PyPI file pages. No wheels are committed. Explicitly prepare them with:

    python3 tools/prepare_release_wheels.py

This is the only online preparation command; it downloads but does not install packages. It extracts metadata and notices for review. The normal launch never calls it. Test the isolated path even if host packages exist:

    ./run --prepare --force-private-python
    ./run --library-dir /data/mus

Review the wheel notices and signed release manifest before redistribution. Other platforms and binary packaging remain open. Do not treat this as a clean-install pass yet.

## Verification

Follow the [M9.8 regression and workstation checks](research/M9.8-runtime.md).
Historical [source launch evidence](research/source-launch-evidence.md)
covers the earlier temporary build path.
