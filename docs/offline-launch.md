# Offline source launch — pre-release candidate

From an Arch Linux / compatible Hyprland session, with an existing WAV library:

    ./run --library-dir /absolute/path/to/wavs

Or explicitly reuse a tested interpreter:

    ./run --library-dir /data/mus --acoustic-python "$HOME/.venvs/cuewire-voice-lab/bin/python"

This is a source launch, not yet a self-contained binary distribution.
Host tools: Python, Bash, Hyprland with working Lua dynamic bindings,
systemd user manager, PipeWire + WirePlumber, FFmpeg, coreutils, Cargo/rustc,
C compiler and pkg-config with libpipewire-0.3 development metadata.
Host ABI, audio server and compositor cannot be supplied as Python wheels.
An initial library or saved valid profile is required by the current UI.

The launcher explicitly enables F, normalization and the existing workspace.
It creates a private .audit/launch/session-* directory and passes it to the
existing guardian. After scope ownership is verified and hotkeys installed,
it checks host prerequisites, selects compatible Python, builds Rust with
locked offline Cargo and the actual C bridge with reserve zero and warnings
as errors. All build/installer subprocesses run inside the existing scope.
No system defaults, package manager, autostart, external user venv creation,
or hidden downloads. After verified inactive scope, the foreground owner
removes its own directory. If inactivity is not verified, it retains the
directory and emits a warning. SIGKILL of the guardian itself is not a
guarantee of disk cleanup. The old explicit session invocation is unchanged.

## Local wheel fallback

Pins initially mirror the historical research requirements (numpy 2.3.5,
scipy 1.17.0). The operator's successful workstation audit reported these exact versions. A compatible explicit interpreter wins; otherwise host interpreter
is checked, then optional local wheels. No silent RAW downgrade.
If no compatible interpreter or reviewed local wheels exist, fail with
instructions. Pillow/fonts are optional capture dependencies; Lean, test
tools and historical neural models are not runtime requirements.

For offline fallback place the exact platform-compatible wheels and
wheels.json in release/wheels or pass --wheelhouse /absolute/directory.
Manifest shape: two entries numpy and scipy, each with filename and sha256.
Manifest itself must be authenticated with release contents; a self-supplied
digest is not proof of upstream provenance. Only direct local wheel URLs
with exact hashes are passed to pip, --no-index --no-deps --require-hashes,
no source builds or cache. Host pip with --python support is needed only
for this path; a private venv without pip is created under the session.
The committed initial wheel lock is specific to CPython 3.14, Linux x86_64, glibc. It records the exact SHA-256 values from the upstream PyPI file pages. No wheels are committed. Explicitly prepare them with:

    python3 tools/prepare_release_wheels.py

This is the only online preparation command; it downloads but does not install packages. It extracts metadata and notices for review. The normal launch never calls it. Test the isolated path even if host packages exist:

    ./run --library-dir /data/mus --force-private-python

Review the wheel notices and signed release manifest before redistribution. Other platforms and binary packaging remain open. Do not treat this as a clean-install pass yet.

## Verification

Run Python operator tests, then both normal and fallback launches on the
target machine, including a fresh checkout and interruption during build
and installation. Verify actual systemd scope disappearance, hotkey release,
socket/node cleanup, and removal of the session directory. The accepted
audio math and 110 Lean sources are unchanged. Both launch paths have now been exercised on the operator workstation.
See [source launch evidence](research/source-launch-evidence.md).
Fresh independent checkout, cancellation matrix and artifact review remain open.
