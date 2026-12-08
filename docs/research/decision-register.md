# Decision register — experiment to implementation

Stage-level synthesis, not replacement of original protocols. Numbers below
are historical reported results, not fresh measurements. Missing private
reports or dependency hashes remain gaps.

## M1–M4: restoration and voice quality

| Stage | Observed outcome | Decision / primary source |
| --- | --- | --- |
| Initial Rust voice restoration | Spectral/voice playground, synthetic and real-voice A/B auditions; external environments separate. | Research only. [Restoration](../voice-restoration.md), [survey](../open-source-voice-research-2026-11.md). |
| M1 | Frozen blind studio track 01 unchanged control of earlier blind 04. B0 clean evaluation, B1 restored, B2 noisy. Historical source audit correlation ~0.790, SI-SDR +2.20 dB vs -11.86 dB B2; about 3 s clip. | Preserve B1; original ordered model/checkpoint provenance must come from actual keys/manifests, not guessed from scores. [Audit](../voice-M1-lineage-and-test-audit.md). |
| M2 | LavaSR, FlowHigh, AP-BWE and restoration trials inferior to preferred M1 on listening. | Rejected as quality winners, not universal disproof. [M2](../voice-research-M2-restoration-beyond-denoise.md). |
| M3 | Conservative EQ, de-essing, leveling, independent mastering of B0/B1. | Later M1 audit rejects M3 auditions as new quality reference. [M3](../voice-studio-M3.md). |
| M4 | Direct ALSA RAW, Rust DeepFilterNet2 with compensated delay, sherpa-onnx DPDFNet2 Soft 12 dB attenuation limit. Operator found CLEAN-003 natural. Delay issue corrected by artificial tail padding then trimming only generated tail; measured delay 30 ms, equal length. | Frozen offline chain; not current F. [Clean](../voice-m4-clean.md). |
| M4 level | 20 ms RMS activity, median active -24 dBFS, bounded gain, smoothed transitions, -2 dBFS sample peak trim. | Separate offline processor, not LUFS/true peak or speech classifier. [Level](../voice-m4-level.md). |

## M5: acoustic echo and negative controls

Problem: physically mixed microphone signal has no isolated simultaneous
clean speech truth. Digital music is not the acoustic copy.

- Train-only FIR: 120 ms/5760 taps, ridge .02, 8192 FFT, 513-tap
  zero-phase 3800 Hz guard applied to echo estimate only. Fresh holdout
  ERLE **0.67881 dB FAILED** its preregistered gate. Later weak-leakage
  explanation does not turn failure into acceptance.
- Doubling playback stream gain .15→.30: reported +5.87/+5.98 dB
  reference-linked power in 500–4000 Hz; motivated OFF negative controls.
- SpeexDSP real-reference ERLE 1.79157/3.79385 dB; ZERO-reference
  1.32978/1.86056 dB. Whole-band ERLE conflates echo suppression with
  reference-independent microphone changes.
- Dual reset states delta=Speex(raw,real)-Speex(raw,zero); add guarded
  delta to raw. Guarded ERLE .33771/1.13593 dB in two earlier level runs.
  Offline hypothesis, not mathematical nonlinear separation proof.
- Chaos-001: 4,318,208 PCM16 samples, 89.96267 s, zero clipped samples.
  Historical audit verified supplied mic/logs but did not possess original
  far-end song. Later listening exporter distinguishes exact PCM16 identity
  from FFT float equality. Do not equate small float residue with an
  accepted arbitrary numeric tolerance.
- WebRTC AEC3 is a comparison candidate, no accepted live implementation.

**Decision:** preserve experiments/failed gates; neither native Speex nor
guarded FIR is final F. F has no digital far-end reference, so no AEC claim.
[Prospective protocol](../voice-m5-prospective-guard-validation.md),
[noise floor](../voice-m5-echo-floor-protocol.md),
[external comparisons](../voice-m5-external-baselines.md),
[chaos audit](../voice-m5-chaos-physical-audit-001.md),
[listening](../voice-m5-chaos-private-listening.md).

## M6: mechanical noise and protection

Anonymous device-event alignment constrained correction support. M6-004
aggressive broad subtraction damaged sustained vowel endings, counterexample
to spectral RMS as sole objective. M6-005 protects vowels; M6-006 uses HPSS,
C_006 accepted. M6-007 adds short attack and guarded tail; operator found
generation 007 noticeably better. Freeze entire A/B/C family: original report
does NOT identify B_007 versus C_007 as winner. No independent unseen physical
session or causal deadline proof at freeze. [M6 freeze](../voice-m6-physical-007-research-freeze.md).
Final F uses acoustic candidates, not this device-event input.

## M7: session ownership

Foreground CLI/TUI, transient systemd scope, socket, temporary global
Hyprland handles, telemetry and workspace. Historical static Lua option not
the accepted dynamic path. No auto-restart. [Lifecycle](../m7-dynamic-hotkeys.md),
[workspace](../m7-tabbed-workspace.md).

## M8: bounded streaming DSP

| Stage | Outcome and decision |
| --- | --- |
| M8.5 | Incremental attack/tail/HPSS, exact fragmentation comparisons to frozen math; long context retained. [HPSS](../m8-5-streaming-hpss.md). |
| M8.6 | Periodicity/distributed first-difference evidence. Synthetic 3 kHz tone also satisfies distributed flag: not a speech classifier. [Evidence](../m8-6-distributed-evidence.md). |
| M8.7a | Positive hybrid listening on reused physical recording, not isolated attribution; R5 36,465 additional changes vs C006 within 38,372 allowed. [Acceptance](../m8-7-hybrid-listening-acceptance.md). |
| M8.7f/g | Standard serial cascade C; strong D increases attack .75→1.125 and tail .50→.75 without widening permission support. [Strong](../m8-7-strong-profile.md). |
| M8.8a–c | Early/ready/cached scheduler preserves D output in recorded comparisons. Ready/cached first regular output at 9728 received samples in one run. [Ready](../m8-8-ready-kernel.md), [cached](../m8-8-cached-profile.md). |
| M8.8d | Compact E genuinely changes math: parallel references from raw, smaller STFT windows. Listener found difference barely distinguishable, keyboard audible, noise nearly absent. E primary low-latency candidate; D retained reference. [Compact](../m8-8-compact-parallel.md), [paced](../m8-9-paced-audit.md). |
| M8.9 | Shared/fixed/sparse E specializations, dry tile skip. Whole record 2,127,872 samples exact in reported comparisons; sparse availability p99 55.725508 vs 102.290161 ms in documented comparison, 20/0/0/0 misses at 60/80/100/120 ms of 8306 blocks. Not physical device latency. [Sparse](../m8-9-sparse-tiles.md), [playout](../m8-9-playout-boundary.md). |

## M9: native delivery, F and user workflow

- M9.0 event-clock alignment, frozen-offset validation: same-session
  residuals and incomplete feature coverage cannot certify calibration.
  [Validation](../m9-0-frozen-validation.md).
- M9.1: E dry bridge, physical reserve-256 run failed source starvation.
  Coordinate-safe raw deadline fallback rather than waiting for late E.
  [Deadline](../m9-1-deadline-bridge.md).
- M9.2b: variable quantum, initial raw lead 3072 frames; prior dry test
  ~52.94% bypass. Not active suppression evidence. [Quantum](../m9-2-variable-quantum.md).
- M9.2c: F replaces event mask with acoustic onset candidates, retains E
  strong spectral estimates/protection. Reused R2/R4/R5 scenes exact
  512/137 fragmentation; operator accepted audible improvement.
  [Preview](../m9-2-acoustic-preview.md).
- M9.2d native active F: available wet coordinate tapered to same-coordinate
  raw, late prefix discarded; full worker/clock fault fatal. [Active](../m9-2-active-acoustic.md).
- M9.4: independent local/send track loudness and user gain, F before digital
  music mix. Physical speaker leakage still possible. [Integration](../m9-4-acoustic-local-loudness.md).
- M9.5–6e: browser, live import, shared single/double/pair gestures,
  private restart profiles, clipboard, mouse/search, local arrows and
  non-inserting caret. [Browser](../m9-5a-binding-browser.md),
  [library](../m9-6a-library-free-live-import.md), frozen original README.
- 2026-12-08 M9.6e: operator reports live UI works, 217 Python tests in
  3.020s, incremental release success without visible warnings.

## Open rather than concealed

Fresh physical holdout, independent speech truth, broad device/room coverage,
speech transient damage, general stationary noise/AEC, physical ADC-to-game
latency, ring/packet and IEEE-754 refinement, dependency/license closure,
fresh-host installation and signed release. The accepted application is not
evidence that every previous research question is solved.
