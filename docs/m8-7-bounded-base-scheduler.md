# M8.7e — bounded base-stage scheduler

Operator reported the M8.7c/d suite green after
06b4e0237b748b44ea8fde6f258562b9b8f96089 (62 expected tests).
Preserve the accepted physical hybrid M8.7a and previous modules.

BaseStream joins the M8.7c acoustic candidate mask, M8.6a/b protective
evidence, M8.7d PCM mixer and incremental HPSS. No legacy C005
zero-phase filter or offline calibration in this base-stage scheduler.
No residual Attack/Tail cascade yet. No live input, capture, playback,
device access or settings changes.

## Scheduling and protection

Signed little-endian mono PCM16 at 48 kHz, <=512 samples per push,
with abs amplitude <0.98 as required by HPSS. Internal grid is 240
samples (5 ms), independent of caller chunking. Every five contiguous
1 ms masks join their corresponding raw/evidence frame. Hold one
additional 5 ms frame to smooth a protective gain transition. For
sample k=0..239, t=k/239, the weight is mask times
max(0,min(g,prev+(g-prev)*t,next+(g-next)*(1-t))).
It never exceeds the current protective cap, never extends the
acoustic support, and gives exact dry PCM when weight is zero.
Startup and partial EOF bypass are inherited; pending EOF masks
are zero. Short streams below 2048 samples bypass without inventing
spectral evidence.

Caller must supply aligned anonymous event anchors via advance and
an exclusive completeness watermark. Missing/late evidence does not
revise already emitted samples. Fragment invariance requires the same
event completeness at each decision; live clock mapping, actual
arrival timing and watermark acquisition are not implemented.
Internal errors require discarding the stream, not attempting to
resume a partially mutated instance.

For uninterrupted regular input the first 512 output samples are
available after 6480 input samples (135 ms from sample zero).
This includes the 24 ms mask lookahead, one-frame smoothing and
HPSS block scheduling on the 240-sample grid, but excludes extra
caller chunk arrival, transport and computation. It is not a measured
live end-to-end delay. Front raw payload bound 2384 samples;
mixer queue bound 5376 samples. Both exclude additional masks,
Python object overhead and internal spectral state. Caller-owned
output blocks are not counted. The scheduler uses bounded arrays,
not preallocated hard-real-time buffers.

## Verification

Seven local tests passed in 3.578 s (NumPy 2.3.5 / SciPy 1.17.0).
The scheduler and test sources were checked by Git blob hash.
Local dependencies: exact copies of the previous base mixer, event
mask and transient detector; transcriptions of periodicity, broadband,
fusion clock arithmetic and the HPSS-only incremental implementation.
No full checkout available locally; Arch exercises actual dependencies.
Independent full-buffer HPSS plus scalar weight calculation compared
exactly in PCM16 for chunks 1,137,512 and mixed sizes. Also tested
nonzero correction, no-event/mouse/unsealed dry identity, first output
schedule, corrected prefix invariance under future input change,
incremental event watermark, zero/short/partial EOF, all protective
gain combinations, bounded queue over 96017 samples, and invalid input.

Exploratory replay: 24017 samples, two synthetic impulses superimposed
on a 173 Hz tone, 512-sample input chunks: 0.201173 s, 3644 nonzero
weights, 542 changed PCM samples, peak front raw queue 2176 samples,
peak mixer queue 5088. These counts are not attenuation or speech
quality metrics. No timing distribution, physical calibration, or
production real-time acceptance is established.

## Verify on Arch

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 69 tests (62 previous + 7 new) if the suite is unchanged.
Next: bounded residual Attack/Tail join and then raw / accepted hybrid /
new engine same-source listening. Independent physical recording,
clock calibration, deadline evaluation and Super+C teardown still
precede any live activation.
