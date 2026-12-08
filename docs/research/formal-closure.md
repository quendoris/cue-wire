# Native audio transport — formal milestone closure

Date: 2026-12-08. Accepted proof checkpoint `04cffa6f0d861a3ad54639ef27899cc4bd810f8c`.
Runtime checkpoint: `7f01096f86880304651712eede41e1f3b5add580`.
Compiler: Lean 4.36.0, x86_64-unknown-linux-gnu, Release, commit
`611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` (previous operator log,
version also enforced by the strict gate).

| Source | Git blob SHA-1 | Accepted declarations |
| --- | --- | ---: |
| formal/AudioContracts.lean | c0069b0b843916b79b7ddbfbf547c7189d751d2e | 30 |
| formal/StreamContracts.lean | ae79d99923f3d6f59391ab6d66d3c6a239b2f551 | 39 |
| formal/RingContracts.lean | 62022880bc182c4d4b1f4cb23887f0bfa51bb7b9 | 23 |
| formal/FinalContracts.lean | cabd8e583ac78528753a2b499cb4d44fa6304aa1 | 18 |
| formal/check.sh | b7c0ebe746036792d30205a95e66e655916a2f52 | — |
| Total | | 110 |

The final operator screenshot displays the ring summary and all final
declarations, including composed_contract, followed by
F02-final axiom audit: 18/18 empty dependency sets (18 reported).
The earlier modules are not visible in this image; they were independently
accepted in previous operator runs, and the sequential gate must pass
them before reaching the final summary. Warnings are treated as errors.
Every explicit project theorem is checked against its named axiom probe.
All 110 reported transitive axiom dependency sets are empty. Upstream
library diagnostic probes are separate, not project theorem dependencies.

SHA-256 of supplied screenshot bytes, computed locally:
`07d67e4558785edaa3b65995be16b62740dabf388a650a2fa984b57642f0c48d`.
Screenshot not uploaded to repository. Evidence is an operator execution,
not an independent assistant kernel run or a signed machine log.

## Implementation mapping and boundary

The native headers were re-inspected at the checkpoint. bridge_push uses
8192 slots, two bytes per sample and a pre-write counter/capacity guard.
deadline_return checks count and nonfuture range, pushes then trims to
min(raw.out, wet.in). active_render uses raw.out for both physical reads,
checks wet cursor alignment and bounds gain by 128 and remaining wet
coordinates; unavailable wet requires zero gain. These correspond to the
successful-prefix model and its explicit guards. Capture/return are
abstracted complete operations with truthful source payloads. Startup
silence is excluded from the PCM publication trace. No theorem establishes
C machine/array/packet refinement, real-time deadlines, block failure
atomicity, physical output, FFT or floating-point mixer correctness.
The finite native arithmetic oracle complements the proofs without
replacing refinement.

The stopping rule in formal-f02-final.md is satisfied for the agreed
formal model. Do not extend the proof corpus merely to increase the count.
Further formal work requires a concrete implementation obligation.
All four Lean sources and the strict checker remain unchanged.

## Next: complete workstation audit

~~~bash
cd /data/cue-wire
LEAN_BIN="$(command -v lean)" bash tools/audit_m96e.sh "$HOME/.venvs/cuewire-voice-lab/bin/python"
~~~

This is a pending local run, not a new pass. It uses a fresh build target,
records toolchain versions, tests, logs and hashes, checks native C and
UBSan, and repeats the full strict Lean gate. Physical acceptance, clean
installation, dependency/licensing review and signed release remain
separate obligations. No release or public presentation in this commit.
