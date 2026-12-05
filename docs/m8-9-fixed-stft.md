# M8.9c — specialized fixed-frame STFT

## M8.9b physical checkpoint
Operator supplied complete report after 111cae38e0c47ef79cb384c7f538d8faf2595194.
2127872 PCM samples identical, maximum delta 0 LSB, all three accepted E
scenes exact. Avoided 16625 duplicate STFT and frequency median calls,
shared queue peak four frames. Original/shared regular availability
p50 50.340932/49.549441 ms, p95 64.437506/67.560701 ms, p99
126.494306/96.840105 ms, max 188.137053/132.346491 ms. Deadline misses
at 60/80/100/120 ms: 668/225/165/109 vs 750/224/69/14 out of 8306
regular blocks; zero EOF misses. Service p50 6.600825/5.974228 ms.
Timing remains variable and 60 ms misses increased. No live deadline
acceptance. Separate regression console not supplied. No private WAV,
report hashes or event data copied here.

## Candidate
The remaining HPSS and Attack producers use the same fixed single-frame
STFT operation repeatedly. Precompute Hann coefficients and scaling;
specialize the legacy SciPy padded=True path, retaining float32 frame,
complex64 window, float64 padded-path multiplication, complex64 spectrum
scale and final complex64 cast. Same scipy.fft.rfft, no private SciPy API.
No change to analysis window placement, frequency median, temporal median,
synthesis, protection, event scheduling or profile. Tail still shares
immutable HPSS spectra. Startup probe compares exact uint32 bit patterns
for zero and seeded random frames against installed scipy.signal.stft.
Mismatch raises rather than silently changing arithmetic. Probe is not
an exhaustive compatibility proof; retain old SharedCompactStream.

## Local verification
NumPy 2.3.5 / SciPy 1.17.0: direct formula compared with frozen single-frame
STFT on 2048 frames for each window (512,1024), including zeros, subnormal
values and alternating zero samples. 1576960 complex coefficients,
zero bit-pattern differences. Exploratory isolated timings for 512:
0.230751316 vs 0.025980372 s; 1024: 0.280536569 vs 0.036953496 s.
Single fixed-order run, not full engine timing. Direct transform formula
tested independently, not full repository integration. Four new tests
cover coefficients, both profiles, fragmentation, short EOF and paced
exact PCM. Full integration and physical audit pending Arch.
Expected 110 tests if previous 106 unchanged.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v

Stop on any red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m89_fixed_audit.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-compact-listening-001 \
      --out .audit/voice-aec/M8-fixed-audit-001

Compare original shared vs fixed paced E, entire PCM exactly and three
accepted E scenes. Aggregate timings only; sequential order does not
control OS scheduling. No new WAV, devices, playback, persistent settings,
or background work. Same input readiness schedule. Actual live event
clock mapping, device transport, bounded live queues and Super+C
teardown remain untested.
