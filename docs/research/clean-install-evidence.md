# Clean source checkout and physical acceptance

Date: 2026-12-08. Published source/documentation checkpoint:
`473c8f9d18653b33089be07f16acae593abb86bd`.

The operator reported all 16 items of the release acceptance checklist
passed, including clean source checkout, isolated Python dependencies,
native compilation, single and double gestures, playback and stop,
simultaneous speech and music, independent mixer controls, live meters,
persistence across restart, bare `./run`, cancellation during compilation,
wheel installation, cue preparation and normal operation, and cleanup.
These are operator-reported results, not an independently replayed test log.

The supplied screenshots show a separate checkout under
`/data/cuewire-release-test-*`, successful pinned NumPy/SciPy installation,
Rust release compilation (11.26 s), and two explicit Ctrl+C interruptions:
one during PipeWire node resolution and one during wheel installation.
Both show KeyboardInterrupt rather than an apparent successful startup,
followed by temporary hotkey release and private runtime removal. The final
checks display an inactive CueWire scope, no immediate children of
`.audit/launch`, no matching output from the process query, and no visible
CueWire clients, sources, sinks, filters or streams in `wpctl status`.
The other PipeWire clients remain present. The exact process exit status
and interruption latency were not captured. The screenshots alone do not
establish the Super+C cancellation matrix; that is operator-reported.

SHA-256 of the four supplied screenshots in upload order:

| Screenshot | SHA-256 |
| --- | --- |
| 1 | `f18bd5cfafee45a7ba2cf48d04aca06f632aecc8c97f22786e7a7b2951010e3e` |
| 2 | `a56840cac98c64e442ae52dcd3b97ba69737abcf6f681cce87607ffbf605aaac` |
| 3 | `866094c25342f3e69f36dda252643731602e2a968ff2966d38cf71f7615e1a5b` |
| 4 | `179756d697e179a87c14556ecad1c3ee571369b5ef350bacbd2c8d140ed10b28` |

Screenshots are not included in this record. This was a clean checkout on
an existing Arch workstation, not a fresh operating system. The runtime
and formal proof sources are unchanged. Cancellation tracebacks are not
classified as startup success; no cosmetic changes to accepted code are
required for this milestone. Distribution inventory, artifact-specific
license review and signed release remain open.
