# Runtime dependency and license ledger — pre-release

This ledger covers the source launcher, native audio runtime and optional reference path. Not legal certification
or a complete binary SBOM. Distinguish required host services, installed build
tools, optional features, and bundled release payloads.

| Component | Role | License / disposition |
| --- | --- | --- |
| CueWire Rust/C/Python | Own implementation | MIT, repository LICENSE |
| Rust std | Native mixer; no Cargo third-party crates | Rust MIT OR Apache-2.0; check actual linked runtime notices for binaries |
| CPython stdlib | UI, supervisor, graph validation | PSF terms; host-provided |
| NumPy 2.3.5 | Optional reference PCM math | BSD-3-Clause, wheel bundled notices separate |
| SciPy 1.17.0 | Optional reference FFT, signal, ndimage | BSD-3-Clause, wheel bundled notices separate |
| PipeWire / WirePlumber | Audio graph and native library | Host provided; PipeWire MIT core with exceptions; inspect exact packaged components |
| FFmpeg | Decode and loudness measurement | Host provided; LGPL/GPL depending on build, not bundled |
| Hyprland | Temporary Lua hotkeys | Host provided; inspect actual installed release |
| systemd, coreutils, Bash | Scope and command helpers | Host provided; do not copy into archive |
| Cargo/rustc, cc, pkg-config | Source preparation only | Host tools; unnecessary for future verified prebuilt bundle |
| pip | Optional private wheel installation / explicit pack preparation | Host provided |
| wl-clipboard | Optional clipboard path | Host provided |
| Pillow / DejaVu Sans Mono | Optional screenshot tool | Not required for playback; review exact licenses if bundled |
| Lean 4.36 | Proof reproduction only | Not runtime |
| DeepFilterNet, SpeexDSP, other historical models | Research record | Not shipped in runtime pack; see research/provenance.md |

Primary upstream references:
- https://numpy.org/doc/stable/license.html
- https://pypi.org/project/numpy/2.3.5/
- https://pypi.org/project/scipy/1.17.0/
- https://github.com/scipy/scipy/blob/v1.17.0/LICENSE.txt
- https://github.com/PipeWire/pipewire/blob/master/LICENSE
- https://www.ffmpeg.org/legal.html
- https://docs.python.org/3/license.html
- https://www.rust-lang.org/policies/licenses

For CPython 3.14 x86_64 glibc, exact wheel filenames and published
SHA-256 are pinned in release/wheels-cp314-linux-x86_64.json. NumPy's
selected PyPI file has published provenance; SciPy's selected file is
listed without provenance. Digest verification is not a signature audit.
Pins match the operator's pasted audit versions (CPython 3.14.10,
NumPy 2.3.5, SciPy 1.17.0). No wheels or model weights committed.

When preparing local wheels, preserve entire unmodified distributions and
extract dist-info metadata/notices for review. NumPy/SciPy wheels may
include OpenBLAS, LAPACK, GCC runtime and other libraries under separate
terms. Inspect the actual wheel notices and any applicable source-offer
obligations; do not replace with a blanket MIT/BSD claim. The local
preparation script is not a redistribution approval.

Before release: inspect exact host/runtime versions and FFmpeg build flags;
inspect wheel notices, native binary dynamic dependencies and linked Rust
runtime; scan the *release archive* for model weights, third-party audio,
private profiles and untracked audit data; verify signed source and
artifact hashes. Do not publish a full development checkout/archive with
ignored .audit contents. Clean installation and cancellation under
Super+C still require physical verification. No signed binary release yet.
