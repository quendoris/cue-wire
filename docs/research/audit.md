# Reproducible audit — research consolidation

## Frozen evidence

Accepted source: `7f01096f86880304651712eede41e1f3b5add580`. Original main: `bc9666344c866e23152e120bb703291f7d66f814`.
GitHub compare: 936 ahead, 0 behind. Archive refs retain both.
Other feature/archive refs preserved. Main advanced without force.

Operator evidence 2026-12-08: 217 Python tests in 3.020 s, OK,
incremental release build finished in 0.00 s with no visible warning.
The chained command also invoked cargo test but the screenshot does not
show the Rust count or fresh-build logs. Operator reported live UI works.
Earlier screenshot showed no remaining matching processes after one exit;
not exhaustive fault injection.

Consolidation changes documentation/formal/audit files, not accepted audio
or UI code. No fresh capture, independent physical benchmark or new test
pass is claimed. Assistant runtime lacks Lean/Cargo; workstation verification
pending. No tag, release or signature verification claim.

## Manual local audit

From repository root:
~~~bash
git switch main
git pull --ff-only
bash tools/audit_m96e.sh "$HOME/.venvs/cuewire-voice-lab/bin/python"
~~~

Requires existing voice environment and preinstalled Lean 4.36.0. No install,
network fetch, device capture/playback or system settings. Fresh ignored
audit directory, clean tracked files required, fresh Cargo target, explicit
version/commit/hash logs. Check Rust all-targets, operator suite, relevant
M8/M9 synthetic suites, native C selftest/build, formal sources. Stop on red;
retain partial logs. Signature verification separately recorded, not
assumed successful. Review axiom list and warnings before release.
The script does not execute the real native audio client.

## Obligation matrix

| Claim | Prior evidence | Still required |
| --- | --- | --- |
| Off-mask identity | Base/residual copy-and-select checks; F01.2 axiom-free Lean model | Implementation refinement |
| PCM range/taper | Native active header, arithmetic oracle, F01.2 axiom-free Lean model | Fresh workstation native compile/test; signed-byte refinement |
| Coordinate conservation | F02 accepted inductive coordinate/ring/composition model; deadline counters and regressions | Actual byte/packet and consumer refinement/verification |
| Spectral equality | Reported exact E comparisons and two STFT probes | FP proof/version coverage and independent inputs |
| Voice quality | M6/M8/E/F listening, reused scenes | New blind holdout; consonant/vowel preservation |
| AEC | M5 failed gate and negative controls | No AEC in F |
| Latency | Offline PCM readiness, native queue age | ADC-to-game end-to-end measurements and under-load misses |
| Runtime/UX | 217-test screenshot, operator reports | Clean install, device changes, failure/exit matrix |
| Privacy | Scope/token/profile policy | Actual cgroup, registry, bind/socket/default check |
| Release | Git ancestry, historical SHA reports | Signed tag, artifact hashes, license closure |

## Independent acoustic validation

Preregister parameters and scenes before observing output. New recordings:
silence, quiet speech, sustained vowels, consonants, clicks alone, mixed
speech/clicks, speaker leakage. Same gain A/B raw/F. Report permission
coverage, off-mask equality at the appropriate stage, changed samples,
overflow, bypass, coordinate losses/duplicates and readiness quantiles.
Changed sample count is not attenuation. Without an independent clean
reference, mixed speech distortion remains unidentified. Separate listening
from objective measures; do not fit to the new holdout.

## Release boundary

First resolve red tests and formal obligations; record source/versions and
audit hashes. Review dependencies, licenses, history/privacy, clean
installation, lifecycle, screenshots. Then decide signed tag and
distribution. Cover/site work postponed. No new public private data.


## 6. Independent native arithmetic audit (executed 2026-12-08)

[Evidence](native-arithmetic-evidence.md): actual active_render, all signed
PCM16 differences × all 129 fade gains × two endpoint translations,
33,816,318 wet cases; all 65,536 dry input values; 128 invalid missing-wet
gains rejected. GCC 14.2.0 normal and UBSan passed. Four reconstructed
headers were checked against the accepted Git blob IDs before compilation.
Not a proof of all PCM pairs or ring histories; no PipeWire client run.
The audit script now reruns both oracle builds.

## 7. Formal baseline and constructive revision

Operator screenshot 2026-12-08: Lean 4.36.0 commit
611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, all 21 baseline declarations
accepted, four warnings. Nine printed results: two axiom-free,
five propext only, two propext + Quot.sound. No Classical.choice or
sorryAx in those nine. New proof revision and strict empty-dependency
gate pending local execution. This does not alter the runtime.

## 8. F01.2 formal acceptance (2026-12-08)

Operator evidence at 59870562c77fe0da456820802a499091a56acad6: Lean 4.36.0,
30/30 empty transitive axiom sets, no visible errors or warnings.
See [formal evidence](formal-f01-evidence.md) for exact scope, compiler
identity and screenshot digest. Standard-library diagnostic probes retain
four propext results by design; these are not dependencies of any of the
30 project theorems. No independent assistant kernel run or complete
runtime refinement claimed. The full audit and F02 remain separate.

## F02.1a accepted

Operator strict gate displays 30/30 F01 and 39/39 F02 empty sets.
See [evidence](formal-f02.md#f021a-acceptance--2026-12-08).
F02.2 ring candidates are pending kernel verification. No runtime code changed.

## F02.2 accepted / F02.3 composition

92 existing theorem declarations accepted with empty axiom sets; operator
screenshot hash and scope recorded in [ring evidence](formal-f02-ring.md).
Final composition is a new candidate, not yet checked. No runtime changes.
The formal investigation is bounded to the implemented core; see the
[stopping criteria](formal-f02-final.md). Full workstation audit remains pending.

## Formal transport milestone closed (F02.3a)

Operator strict gate completed on Lean 4.36.0: 110/110 audited project
theorems with empty axiom sets. The [closure record](formal-closure.md)
identifies frozen sources and evidence. This discharges the stated model
obligations, not whole-program verification. The remaining local audit,
physical checks, licenses and release integrity are separate. No new
proofs or runtime changes in the closure commit.

## Workstation scripted audit — operator result

Operator screenshot 2026-12-08 shows all scripted checks returned zero,
F02-final 18/18, and Audit exit=0; evidence directory
.audit/research-m96e-EEuRThHQ. SHA-256 of supplied screenshot:
6739c7ec5fd76e71e53a4846c5317e20d41bd41b227a79850df2123a170116e4.
This establishes the scripted gate's success on the operator workstation,
not inspection of every underlying log, compiler warning, signature,
individual count or physical check. The local SHA256SUMS and exact
commit.txt remain to be reviewed; no log or screenshot uploaded.

## Source launcher operator acceptance

Existing-interpreter and private wheel paths reported successful on the
operator workstation. Screenshot confirms private wheel installation,
native build and cleanup; [evidence and limits](source-launch-evidence.md).
User documentation may proceed; independent release gates remain open.
