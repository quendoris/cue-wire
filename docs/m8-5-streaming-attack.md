# M8.5a — bounded streaming reproduction of the M6-007 attack reference

Operator reports M8.4a tests passed and supplied a real slot-4
normalization report: integrated loudness -8.3 LUFS, estimated true peak
+1.3 dBTP, fixed gain -11.70 dB, neither boost nor peak limited.
Calculated post-gain values are -20.0 LUFS and -10.4 dBTP, not new
measurements. Music transport and normalization remain unchanged.

## Frozen reference

Read docs/voice-m6-physical-007-research-freeze.md and
tools/voice_m6_residual_comb.py (Git blob
e5d67410d96d6447484266c9fb0d04476d8d00c9 as recorded at freeze).
Do not change the original files. M6-007 acceptance is of the
offline generation, not a named B-versus-C selection or real-time DSP.
C006 is the prior explicitly selected baseline.

The new code reproduces ONLY the short spectral reference in
spectral_references(), on an already processed C006-equivalent
48 kHz mono sequence. It does not yet produce a cleaned microphone
signal. No live event reader, microphone capture, device access,
routing changes or persistent personal measurements.

## Finite support calculation

For an interior output sample at t, overlap-add synthesis depends on
STFT centers within N/2 samples of t. Each center's harmonic median
depends on the 12 previous and 12 next centers (25 total), each
separated by H=128 samples. Each analysis window extends by N/2.
The conservative dependency radius is therefore

    R = N/2 + 12*H + N/2 = 2048 samples.

At 48kHz this is 42.666... ms in each direction. The frequency median
has no additional time extent. Both analysis and synthesis are on the
same global hop lattice. At true finite-stream endpoints, use the
frozen zero-padding and reflected median boundary semantics, not
artificial padding at an internal block boundary.

M8.5a emits fixed 512-sample blocks, with a partial block only at
explicit EOF. It retains R previous samples and waits until it has
R samples following the block. First regular output requires 2560
received samples (53.333... ms of input); chunk arrival can introduce
up to 511 additional samples of waiting, plus processing/transport
time. This is not a measured end-to-end latency.

The owned input buffer has an explicit maximum of 5120 float32
samples (20480 bytes), including a new incoming chunk. FFT/median
temporary arrays and returned outputs are separate bounded working
memory; the number is not total process RAM. No dependence on the
duration of the stream. The caller consumes the returned blocks.

## Verification

tools/voice_m85_attack_stream.py preserves the frozen short-stage
frequency weights, float32 STFT, two median filters, ratio and ISTFT.
It computes local overlapping contexts, so many STFT frames are
recalculated. That is deliberate for this first numerical reference,
not an optimized DSP implementation.

Local reproduction run with NumPy 2.3.5 / SciPy 1.17.0:
five test methods passed, including eight lengths (512 to 48137)
with two chunk sizes (137,512), exact float equality, bounded
input buffering, causal-prefix invariance given the lookahead,
boundary impulses, silence and invalid input. A one-second random
signal took approximately 0.62s to stream in one exploratory
timing run; not a real-time deadline or performance guarantee.
The sixth test calls the unmodified frozen spectral_references()
directly with a synthetic signal, and still needs running on Arch.

    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover \
      -s tests -p 'test_voice_m85_attack_stream.py' -v

No original personal audio is needed for this test. No new recording.
The current working live PCM and normalized paths are unchanged.

## Remaining dependencies and next stage

A similar finite spectral radius (before external voice guards) is
4352 samples for the M6-006 2048/256 19-frame median and 5376 samples
for the M6-007 2048/256 27-frame median. These are conservative
geometric dependency bounds for the spectral parts, not total delay.

The frozen pipeline also uses forward/backward IIR filters
(sosfiltfilt), calibration from full explicitly isolated phases,
voiced periodicity, morphological closing, anticipation and hold,
adaptive acoustic event masks, and pitch harmonic protection.
A general IIR forward/backward pass is not strictly finite-support.
It cannot be made exactly equal for arbitrary future samples merely
by choosing a larger fixed buffer. A bounded approximation or
causal redesign must be named and validated as a different model.

Next, separate and freeze the finite spectral dependencies and
compare causal/finite-context protective filters, then construct
an anonymous event/sample-clock contract. All event data, if ever
captured explicitly in a later stage, is class plus monotonic
timestamp only. No key or button identity, text, coordinates, or
persistent event monitoring. Require sample-aligned replay, off-event
identity, new independent physical speech/click evaluation, sustained
vowel and consonant protection, latency/CPU budgets and Super+C
cleanup before any live activation.
