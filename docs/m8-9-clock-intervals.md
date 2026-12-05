# M8.9f — conditional sample clock intervals

## M8.9e physical replay checkpoint

Operator supplied M8.9e report after 5f219e746d3330225ed3dc2174313da9268a66a0.
Fixed and sparse PCM match all 2127872 samples and all three accepted E
scene WAVs, max 0 LSB. Sparse analysis/synthesis counts 5003/5908,
740 active and 7572 dry tiles. Sparse first output 43.982249 ms,
regular availability p99 57.524412 ms and max 68.682203 ms.
Regular deadline misses 36/0/0/0 at 60/80/100/120 ms.
Virtual playout at 80,100,120 ms returns all 8312 wet blocks and
zero changed samples vs E. At 60 ms, 36 dry blocks (9216 samples),
5933 changed vs E. Synthetic FIFO stress at 80 ms with 100 ms
delay every 257 wet publications: 7881 wet blocks, 431 dry blocks,
110336 dry samples and equal late wet discard count, 6318 samples
differ from E. All 2127872 output coordinates preserved.
Raw ring peak at 80 ms is 3840 samples; both PCM rings occupy
32768 bytes. This verifies virtual consumer logic, not an actual
device or independently scheduled consumer. Two successive sparse
paced audits had zero 80 ms misses; no worst-case guarantee.
No separate regression console supplied. No raw report, private
audio, or individual event data committed.

## Clock contract

An anchor is an absolute integer PCM sample coordinate s and a
closed interval [l,u] of monotonic nanoseconds containing the
physical time of that coordinate. Caller must establish actual
timestamp meaning; a callback arrival timestamp is NOT in general
a sample acquisition timestamp. The continuous clock coordinate
is assumed strictly increasing with rate between
48000*(1-d/1e6) and 48000*(1+d/1e6) samples/s for every projected
interval, not merely average drift. d=200 ppm and 100 ms horizon
are experimental parameters, not measurements of this hardware.

For an event time bracket [p,q], possible displacement in time is
[p-u,q-l]. Project its endpoints through extreme rates, choosing
the high rate for a negative lower displacement and low rate for
a negative upper displacement. Add s and round each rational
endpoint to nearest integer, ties-to-even. Monotonicity of rounding
gives inclusive coordinate bounds. Only singleton nonnegative
intervals can be requested as unique anchors. Ambiguous or
out-of-horizon queries raise without inventing a timestamp.
Observations with nonmonotonic coordinates/time, impossible rate
or excessive gap latch a fault. Adjacent observation consistency
is necessary, not a global proof of the clock model. Retain one
anchor only; no regression fitting or automatic recovery.

If acquisition has certified all original event timestamps below T
have been delivered, and class correction subtracts no more than D
nanoseconds, the lower projected coordinate of T-D bounds every
unseen corrected event from below under the same clock assumptions.
The nonnegative bound is conditional on no pre-origin corrected
events entering the stream. No watermark advancement, monotonic
seal policy, device read or correction is performed by this module.
Event lateness, acquisition completeness, timestamps, drift and
offsets still need real hardware evidence. The current DSP is
unchanged; do not connect ambiguous anchors to it.

## Verification

Six new standalone tests passed locally in 0.167 s. Exact Fraction
arithmetic, nominal clock and half-sample ties, interval ambiguity,
horizon, 10000 seeded affine trajectories with rate and timestamp
uncertainty, fault latch, offset watermark, pre-origin rejection
and 1000 successive observations. All sampled true rounded
coordinates contained in predicted intervals. These are synthetic
model checks, not a measurement of hardware accuracy. Source and
test blobs verified:
8a09f1b90726945a0cec4295d3bc7d73e3331583
7d985f93da050de900f8d1f1722a480b89c8529c

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v

Expected 127 tests if previous 121 unchanged. Full regression
pending Arch. No repeat of the old WAV audit is necessary for
this isolated module. Next investigate actual PipeWire capture
position/timestamp semantics and anonymous event source clock.
Start with a finite manual diagnostic, no DSP correction or
persistent routing. Then independent acquisition and consumer
ownership, safe fault bypass and Super+C process-tree teardown.
No background work, autostart, device access, or system changes
introduced in this step.
