# M8.5d — incremental C006 HPSS

Operator reported all 16 M8.5a/b/c tests green on Arch after
0db72aa574f2dab53415091335a6e1feee507051. Preserve all frozen M6 sources
and accepted a/b reference implementations. Extend the shared M8.5c
IncrementalStream with a third kind, 'hpss'; the attack and tail math
is unchanged. This is a new reference kernel, not the entire C006
pipeline, and not a live microphone switch.

## Exact spectral model

Source: tools/voice_m6_percussive_hpss.py, harmonic_percussive_reference.
Hann STFT 2048, hop 256, time median 19, frequency median 21.
Preserve multiplication order for percussive and harmonic energy,
denominator, and quadratic 650–1450 Hz rise with 11500–13500 Hz taper.
The 1e-13 denominator term is part of the frozen mask, not an equality
tolerance. The kernel uses original microphone samples, unlike the
M007 attack/tail which take a C006-equivalent residual.

Conservative radius 2048 + 9*256 = 4352 samples (90.667 ms).
First regular output requires 4864 received samples (101.333 ms), plus
chunk arrival, computation and transport. Frame count ceil(N/256)+1.
At most 19 cached spectra/amplitude/median frames, input buffer at most
2048+512 samples; no external frame guards. The input length extension
2048..47999 has fragmentation/silence tests but is outside the frozen
public reference's >=48000 sample contract.

## Evidence

Local NumPy 2.3.5 / SciPy 1.17.0, OPENBLAS_NUM_THREADS=1.
Five HPSS test methods passed in 3.665 s; five pre-existing incremental
test methods passed in 2.541 s. Local frozen HPSS and PCM mixer were
transcribed from GitHub for numerical comparison; local mixer transcription
does not replicate all original input validation. Arch imports the actual
original functions. 12 reference/fragmentation combinations (48000,
48001, 48137, 96017 samples x 3 chunk schedules), silence/short EOF,
immutable prefix, invalid inputs and block PCM16 mixer equivalence.
Exact array equality; no tolerance. Both frozen B006 and C006 mixer
outputs matched full-buffer computation, including raw PCM outside events
and baseline PCM outside voice protection on the synthetic fixture.

One 48000-sample fixture, 512-sample chunks, exploratory timing:
0.128906 s, max abs delta 0.0, 189 analysis and 189 synthesis frames,
peak input 2304 samples, peak cached frames 19, peak output accumulator
5632 samples, zero guard rows. Not a real-time deadline measurement.

## Arch verification

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m85_*_stream.py' -v

Expected 21 tests (16 previous + 5 HPSS). Actual Arch result pending.

## Next

The three finite spectral kernels are available. The frozen PCM mixer
is pointwise and can be called on aligned blocks; this is not yet a
streaming scheduler. C005 baseline, event masks, and voice-protection
generation depend on the older noncausal filtering/calibration.
Do not substitute a different algorithm and claim equivalence. Study
finite-context/causal protection separately, then align the streams and
measure deadlines and speech integrity on independent physical evidence.
No capture, input identity, live routing, settings changes, daemon or
autoplay. Super+C teardown remains a prerequisite for live use.
