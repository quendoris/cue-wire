# M8.6a — causal periodicity evidence

Operator reported all 21 M8.5a–d tests green after 5bc4c1ee44e69884f502c49c1e6385e9ffa2633a.
The three accepted spectral kernels and frozen M6 remain unchanged.

## New model, not equivalent to frozen pitch guard

Frozen M007 uses sosfiltfilt and resample_poly; its dependence on future
samples cannot be reproduced exactly by a fixed causal buffer. This
candidate instead uses a causal fourth-order Butterworth bandpass
(90–470 Hz, SOS, zero initial state), selects the last filtered sample
of each 24-sample group (2 kHz), and evaluates a trailing Hann-weighted
100-sample window every 10 decimated samples. Decimation has only the
bandpass as antialias filtering; alias rejection and IIR phase delay
are not yet characterized. The lag range 7..22 and energy/correlation
thresholds .001/.66 are inherited from M007, not newly calibrated.
Discrete candidate pitch range is approximately 90.9–285.7 Hz, not
90–470 Hz. Periodic evidence is not a validated speech activity detector.

Each Evidence row has an exclusive absolute input watermark, pitch,
correlation, energy, periodic flag and held flag. First complete
window at sample 2400 (50 ms); subsequent rows every 240 samples
(5 ms). Timestamp is availability in input sample coordinates, NOT
an acoustic center estimate or measured transport latency. No
backdating or EOF padding. Hold persists for 5760 samples (120 ms)
after the last positive periodic evidence, with a strict exclusive
expiry. Experimental hold chosen for this candidate; not calibrated.
A missing or negative evidence row means UNKNOWN, not speech absence.
No gate or audio correction is enabled by this module.

Owned state includes 100 decimated values at most, SOS state and
fixed window. No duration-dependent history. Caller consumes emitted
rows. Input is finite normalized mono at 48 kHz, <=512 samples per
push, absolute amplitude <=1; invalid inputs rejected before mutation.
No audio/event capture, device access, routing, or persistent data.

## Local evidence

NumPy 2.3.5 / SciPy 1.17.0, OPENBLAS_NUM_THREADS=1:
five unittest methods passed in 1.874 s. Exact evidence equality
(including floating values) for chunk schedules 1, 137, 512 and
1/127/511/33, prefix invariance, startup, tone cases 110/173/240 Hz,
silence, hold expiry, malformed input and terminal state.
One-second 173 Hz sine yielded 191 rows; after 250 ms all estimates
were 166.667 Hz (lag 12). One exploratory replay took 0.03349 s.
A tone ending at sample 24000 still gave positive evidence through
26400 and held evidence through 31920; this includes window/filter
memory and the explicit hold. An isolated synthetic impulse at
sample 10000 produced no positive periodic frames in one probe.
None of these establish real speech fidelity or click rejection:
ringing, other pitches, consonants and whispers remain unvalidated.

## Verify on Arch

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56]_*.py' -v

Expected at least the 21 accepted spectral tests plus 5 new tests.
For exactly the new tests use test_voice_m86_periodicity.py.

## Next

Separate nonperiodic speech protection and event-conditioned evidence
from periodicity. Assess calibrated noise, onset/offset, ringing and
consonants; measure filter phase/aliasing and compare against frozen
offline masks on private local replay before any mixer integration.
Design sample-clock scheduling with explicit unknown/late policies.
No automated live activation. Super+C cleanup and independent physical
evaluation remain gates.
