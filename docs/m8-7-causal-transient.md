# M8.7b — causal acoustic transient evidence

## Baseline
Preserve the positive M8.7a physical hybrid listening checkpoint
(b827b3fafb917f81d84e37cda49c7e1edb7875e8) and all frozen M6 sources.
This step begins replacement of the old noncausal acoustic-mask frontend.
No change to the accepted listening candidate or live audio path.

## Model
A new causal Butterworth bandpass (prototype order 4, bandpass order 8,
four SOS sections, 1300–9000 Hz) uses zero initial state and processes
complete 48-sample blocks at 48 kHz. RMS is computed on each 1 ms block.
For frame k, the background is the median of frame RMS values k-93
through k-32 inclusive. The most recent 31 prior frames are excluded.
The threshold is max(0.0005, 4*max(background,1e-9)).
Evidence is positive if current RMS >= threshold. The parameters are
inspired by frozen M6 acoustic_peak, but the background is relative
to the current frame, not a calibrated event center. This is a distinct
causal model, not equivalent to sosfiltfilt or centered envelope RMS.

First 93 frames have unknown transient status; the first complete
background estimate is at exclusive sample watermark 4512 (94 ms).
This is startup history, not 94 ms of lookahead or physical latency.
No future samples, no partial EOF padding, no backdating. Causal IIR
phase/group delay must be characterized before acoustic-event alignment.
At most 93 RMS values, 559 pending samples including incoming chunk,
fixed SOS state. No duration-dependent signal history.

## Local verification
NumPy 2.3.5 / SciPy 1.17.0; OPENBLAS_NUM_THREADS=1.
Six new unittest methods passed in 0.399 s. Exact equality against
continuous causal SOS filtering and independently computed background
medians, exact fragmentation equality (1, 137, 512 and mixed chunk
sizes), prefix invariance, incomplete EOF, silence and impulse response,
invalid-input state preservation and closure.

One exploratory 48000-sample replay with a 0.5 impulse at index 9600:
1000 rows, positive transient watermarks 9648 and 9696, first ready
4512, peak pending storage 544 samples, elapsed 0.10562 seconds.
Not a latency distribution or real-time performance guarantee.
A noise burst resembling a fricative onset also triggers; retain this
as an explicit ambiguity counterexample. Neither positive nor negative
evidence is speech identity or permission to modify audio.

## Verify
    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 49 tests if the previous suite is unchanged (43 + 6).
Local execution covered the six new tests, not the entire repository.
Next: associate transient evidence with calibrated anonymous event
anchors using bounded lookahead and explicit completeness; construct
finite per-sample attack/tail masks and causal protection policy.
Then replay against the accepted hybrid and raw PCM. No new physical
recording needed for initial comparison. No device reads, monitoring,
routing, playback, services or autostart. Super+C teardown remains a
prerequisite before live activation.
