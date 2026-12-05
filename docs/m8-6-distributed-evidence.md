# M8.6b — causal distributed acoustic evidence

Operator confirmed all M8.6a tests passed after
66b400e7977dd76f0cb84d6a2b21d58f547dc97b. Earlier kernels unchanged.

BroadbandStream is an experimental protective cue, not a detector of
speech identity or a permission to suppress audio. It uses first
differences at 48 kHz (including the preceding sample, initially zero),
on disjoint 240-sample blocks. First difference is a high-frequency
proxy, not a band-separated measurement. Each row reports exclusive
sample watermark, RMS of differences, peak/RMS (zero on zero RMS),
fraction of absolute differences >= .005, distributed flag, sustained
flag and held flag. Distributed means RMS >= .003, crest <= 6 and
occupancy >= .25. Four consecutive distributed frames are required for
sustained evidence (20 ms on the aligned grid). Hold is 3840 samples
(80 ms) from the latest sustained row, with exclusive expiry. Parameters
are exploratory, not calibrated to physical speech or keyboard.
First row at 240 samples, no backdating or partial EOF padding.
At most 751 pending samples including the incoming chunk, plus scalar
state. Missing or negative evidence means unknown, not no speech.

## Local verification

Five unittest methods passed in 0.374 s, including exact equality of
all evidence values across 1, 137, 512 and 1/127/511/33 sample chunks,
future-prefix invariance, sustained synthetic noise and hold expiry,
silence, sparse impulses, explicit ambiguity counterexample, invalid
input and EOF. A separate one-second Gaussian-noise replay with
512-sample chunks took 0.004683 s, 200 rows, 197 sustained rows,
peak pending storage 736 samples. Timing is one exploratory measurement.

Sparse .5 impulses spaced 50 ms apart did not produce sustained evidence.
A synthetic 3 kHz tone DID produce sustained evidence: the feature is
not specific to nonperiodic sounds or to human speech. Retain this
counterexample as a regression, do not reinterpret a green test as
speech classification accuracy. No real speech or mechanical recordings
used. No automatic mixer integration.

## Arch

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56]_*.py' -v

Expected at least 31 tests (21 spectral + 5 periodicity + 5 broadband).
Source and test Git blob hashes verified against local tested files.
Next: explicit anonymous event/sample-clock replay and conservative
fusion of the two evidence streams with missing/late data handling.
No capture, audio routing, system changes, services, key identity,
or persistent monitoring. Independent physical evaluation and
Super+C teardown remain prerequisites for live operation.
