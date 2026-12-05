# M8.7f — bounded residual cascade and private A/B/C listening

Operator reported all M8.7e tests green after
1f77927d424e7d8d64357c44766aa50df856a9d6 (69 expected).
The positive M8.7a hybrid and all previous modules remain unchanged.

## DSP contract
CascadeStream taps the existing BaseStream's finalized weight stream and
original periodic evidence. It feeds contiguous base PCM into parallel
Attack and Tail incremental kernels, synchronizes references by absolute
sample offset, then rounds PCM16 once for the residual stage:
round_even(base - 32768*w*(0.75*attack + 0.50*tail)).
Gains are experimental, not calibrated. The same finalized base weight
is used; no additional support or new permission is introduced. Zero
weight gives exact base PCM (and the base itself gives exact raw at zero
weight). Tail guard uses latest original periodic row at or before each
256-sample center (terminal center clamped to complete evidence grid).
Known pitch gives harmonic notches; missing/negative evidence protects
bins below 4200 Hz. This is a protective heuristic, not speech truth.

HPSS can produce valid PCM16 outside the strict spectral input range
abs(x)<0.98. Such samples retain their base PCM exactly in residual
output; only the residual analysis surrogate is limited to +/-32112
PCM units. This may affect neighboring reference estimates and is
not a claim of source fidelity there. Residual candidate overflow
bypasses the sample rather than clipping it. Raw inputs still obey
the original base strict amplitude contract. Internal errors require
discarding the instance. No new devices, playback, capture or routing.

Tap bounds: 8192 weights and 64 pitch rows. Residual join bound: 6400
base PCM sample positions plus matching weights and earlier Attack
references; does not count temporary arrays or spectral states.
First 512-sample output block available after 12000 raw samples (250 ms)
with single-sample arrival; with 512-sample pushes observed at 12288
(256 ms). This is a dependency/scheduling milestone, not physical
latency. Optimization of the cascaded contexts is required before
interactive live acceptance.

## Local evidence
Six new tests passed in 7.242 s, NumPy 2.3.5/SciPy 1.17.0,
OPENBLAS_NUM_THREADS=1. Source and test blobs match locally tested
files. Local dependencies: exact copies of M8.7e scheduler, M8.7d mixer,
M8.7c mask and M8.7b detector, transcriptions of spectral math,
periodicity, broadband and fusion arithmetic; Arch tests actual
repository dependencies. Exact PCM16 against independent full-buffer
STFT/ISTFT Attack/Tail and the prior scalar-weight/HPSS oracle, four
chunk schedules, nontrivial prefix invariance, incremental watermark,
short/partial EOF, dry bypass, analysis limiting, bounded long replay.
Synthetic 24017 sample fixture with two impulses and 173 Hz tone:
0.428777 s computation in one exploratory 512-chunk run, 3644 base
nonzero weights, 510 residual-changed samples, 691 changed vs raw,
peak residual positions 6144, weight tap 6097, pitch cache 29,
no unsafe analysis or overflow. Not a physical or deadline measurement.

## Private listening export
The new exporter replays the original pinned M6 capture and previously
validated alignment using the bounded CascadeStream. The complete
offline event list is used to seal rolling sample-coordinate watermarks;
this does NOT establish live clock drift or watermark acquisition.
A and B are copied byte-for-byte from existing M8-hybrid-listening-001,
after verifying its local report and SHA256SUMS, source hash and A
PCM against the original. Local hybrid hashes are self-consistency
checks, not a separate trusted signature. C is newly computed, without
legacy C005 or its masks. The exporter itself stores full recordings
for WAV output; the DSP stage is bounded. It is not a live router.
Physical export has not been executed here: the private files are
only available on the operator's Arch system. No new capture needed.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[567]_*.py' -v

Expected 75 tests (69 prior + 6). Stop on red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m87_cascade_abc.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --hybrid .audit/voice-aec/M8-hybrid-listening-001 \
      --out .audit/voice-aec/M8-cascade-listening-001

    cd .audit/voice-aec/M8-cascade-listening-001
    sha256sum -c SHA256SUMS
    pw-play R5_voice_clicks_holdout/A_original.wav
    pw-play R5_voice_clicks_holdout/B_engine_hybrid.wav
    pw-play R5_voice_clicks_holdout/C_engine_cascade.wav
    cat report.json

Repeat R2/R4 if desired at identical playback volume. Compare keyboard
attack and tail, vowels, consonants, artifacts and voice naturalness.
No gain normalization. If C is weaker than B, keep B as benchmark and
investigate masks, protective vetoes and reference strength rather
than blindly increasing gain. New independent physical capture,
latency/deadline evaluation, live clock mapping, PipeWire integration
and Super+C process teardown remain necessary.
