# M8.7a — physical hybrid listening acceptance

Operator supplied a successful local M8.7a report and positive listening
feedback on 2026-12-05, after c89939e667f8059ce1243105fa5a5303d723ebc1.
The operator described the difference from the unprocessed original as
clearly noticeable and substantial, and reported that the sound improved
even on the somewhat noisy recording. The operator was pleased with the
protective behavior. This is subjective acceptance of the hybrid A/B
candidate against raw input, on the previously used physical capture.

## Aggregate replay evidence

Both versions used common gain 1.0. The report identified legacy offline
C005 and masks, live_ready=false and independent_physical_holdout=false.

| Scene | Samples | Changed vs raw | Changed vs C006 | Residual allowed |
| --- | ---: | ---: | ---: | ---: |
| R2 keyboard isolated | 432050 | 113148 | 0 | 0 |
| R4 voice stage | 288050 | 8078 | 0 | 0 |
| R5 voice and clicks | 423657 | 141129 | 36465 | 38372 |

Across the whole recording: 403538 samples changed vs raw, 38372
residual-allowed samples, 36465 changed vs C006. The reported additional
residual changes are confined to R5: 8.61% of that scene's samples,
with 9.06% allowed. These fractions are not attenuation, SNR, or
a measurement of speech damage. The replay reported 17.9921 s compute
time for the hybrid replay phase; this excludes earlier offline C005
preparation and is not end-to-end latency or a deadline measurement.

The successful exporter implies its in-code off-mask PCM checks completed.
A separate 43-test console result and sha256sum verification output
were not explicitly supplied in this feedback. Do not manufacture them.
No individual event times, private report, WAVs or output file hashes
are copied here.

## Decision and limitations

Retain M8.7a as a positive physical listening checkpoint. Do not change
its parameters retroactively. The A/B compared raw vs the entire hybrid,
not C006 vs hybrid or M007 with and without the new guard. Thus the
incremental benefit of the new protective model is not isolated by this
listening result. No independent recording, clean speech ground truth,
or live microphone acceptance is established. The source predates
the operator's quieter mouse setup.

Next engineering stage: replace remaining offline C005/acoustic mask
dependencies with explicitly named bounded/causal candidates, retain
this hybrid as the acoustic benchmark, and test sample-clock join and
dry bypass before live routing. For attribution use same-gain raw,
frozen C006 and candidate comparisons on the existing source, then
an independent new physical capture with voice, consonants, sustained
vowels and keyboard overlap. Require latency/deadline and Super+C
teardown validation before live activation. No autostart, background
monitoring, or persistent settings changes.
