# M8.7d — aligned HPSS base mixer candidate

Preserve M8.7a as the accepted listening benchmark and M8.7c at
5db3880cc371d785380b6281e935fe50455c5f7b. M8.7c Arch test result
has not been explicitly reported; do not assume it passed.

This is a new base-stage candidate to replace the legacy C005/C006
composition, not numerical equivalence to that composition. No legacy
broadband antiwave, zero-phase filter, or isolated-phase calibration
inside the new mixer. Use the accepted incremental HPSS reference
on raw PCM, with the new keyboard candidate mask and 5 ms evidence.
The caller must assemble correctly aligned finalized masks/weights
and references; this stage is not a complete pipeline or live router.

## Protective policy
For each 240-sample frame, missing periodicity or broadband evidence
gives zero gain. A broadband distributed or held flag vetoes all
base correction, including when periodicity is positive. Positive
periodicity or its hold limits HPSS subtraction to 0.25 times the
candidate mask; otherwise the cap is 0.50. Negative evidence is not
proof of no speech; positive acoustic/event mask is still mandatory.
Partial EOF is dry. These gains are exploratory, not calibrated.
Frame weights may change abruptly at 5 ms boundaries; a bounded
transition inside permitted support is a scheduler integration task.
No claim of actual speech integrity or click attenuation yet.

## PCM join
AlignedBaseMixer queues raw PCM16 and finalized weights (0..0.50),
then consumes contiguous HPSS references with matching absolute sample
indices. Chunks have 1..512 samples. Queue capacity 5376 samples
(4352 HPSS dependency context + two 512 blocks); logical payload
53760 bytes, excluding NumPy temporaries and spectral kernel state.
Output is round-to-nearest-even(raw - 32768*(weight*reference)).
Zero weight preserves raw PCM exactly. Nonfinite reference is rejected;
out-of-range candidate PCM is bypassed samplewise, counted, not clipped.
No offset mismatch, over-capacity push, or unconsumed EOF is accepted.
No device access, capture, persistent state, or automatic playback.

## Verification
Five standalone tests executed locally with NumPy 2.3.5 and passed
in 0.053 s: policy priority, missing and partial EOF, exact PCM including
ties/overflow, chunk fragmentation and bounded queue over 96017 samples,
invalid input/offset and finish. The sixth test integrates actual
IncrementalStream('hpss') and frozen harmonic_percussive_reference;
not executed locally, pending Arch. Source/test blobs matched local
files. No physical listening or throughput claim.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 62 tests (56 from M8.7c suite + 6 new), assuming unchanged suite.

## Next
Bounded scheduler: join event mask at 1 ms, protective evidence at
5 ms, raw and spectral blocks at 512 samples, smooth weights strictly
inside permitted support and define missing/late bypass. Then cascade
the residual Attack/Tail kernels and export same-source raw/hybrid/new
candidate A/B/C with no normalization and no old C005 dependencies
in the new candidate. Independent physical calibration, deadline
measurement and Super+C teardown precede live activation.
