# M8.8d — compact parallel raw-spectrum candidate E

## M8.8c physical acceptance

Operator supplied successful screenshot after c0d662a7b033ff9941b4317e7d91a5e081b96124.
All 2127872 samples matched, 0 LSB maximum delta, all three accepted
D scenes exact. Ready vs Cached compute 31.954363726079464 s /
27.489118378027342 s; service p50 7073117 / 6412414 ns, p95
11782031 / 9245100 ns, p99 18596943 / 10608934 ns, max
29792540 / 21047441 ns. Over-budget calls 323 / 41 of 4156.
Simulated final debt 0 for both; Ready peak debt 366089716 ns,
Cached peak debt 11598547 ns (verified from enlarged screenshot).
First regular output actually returned at input watermark 9728
(202.667 ms with 512-sample pushes) for both. Cached event bounds
calls 35434, actual evaluations 223, cache peak 6. No overflow or
unsafe analysis. A single offline comparison is not a controlled
benchmark or device deadline measurement. Separate regression
console not supplied. No private audio or individual event data
committed.

## New candidate (not equivalent to D)

Retain D and CachedCascadeStream unchanged. E runs all three spectral
references in parallel on original PCM, rather than analyzing the
already mixed HPSS base in Attack and Tail. Same-process dependency
overlap, not parallel OS threads. Retain exact original event-mask,
cached peak, periodic and broadband evidence, protective cap,
smoothing and gain profiles; no expanded correction support.
New spectral tuples (window, hop, temporal median radius, frequency
median bins):
HPSS (1024,128,3,11), Attack (512,128,3,19),
Tail (1024,128,4,11). Old tuples (2048,256,9,21),
(512,128,12,19), (2048,256,13,21).
Hann and spectral arithmetic are inherited; frequency weights
recomputed on each new FFT grid. Tail guard uses the latest completed
5 ms raw periodicity row at or before each 128-sample center.
Unknown pitch protects below 4200 Hz as before. Shortened frequency
and time context changes the estimator; the frequency median size
11 approximately retains bandwidth of 21 bins at 2048.
Harmonic separation and suppression quality are not established.
The base PCM uses the existing HPSS mixer; residual uses raw Attack
and Tail references with D's 1.125/0.75 coefficients and identical
finalized base weight. Two PCM rounding stages retained. Base samples
outside the residual amplitude contract bypass residual correction;
raw spectral input is unchanged and still subject to the original
strict abs(x)<0.98 contract. Candidate PCM overflow bypasses, never
clips. No claim that parallel subtraction cannot overcorrect; physical
listening is mandatory. Off-weight PCM identity is required.

## Dependency model and bounds

All three references finalize on 256-sample blocks. HPSS sufficient
future context relative to the output block end is 1280 samples,
Attack 768, Tail 1408. Their maximum is 1408 (29.333 ms), not the
serial 9216 of D. Original finalized weight horizon W=max(0,n-1440)
on 240-aligned input watermarks. Join only when all three references
and finalized weights cover the next block. Independent integer
model evaluated 10000 successive frames. First regular 256-sample
block at n=1920 (40 ms) with sample-level arrival, or n=2048
(42.667 ms) with 512-sample pushes. At first join spectral ready
counts HPSS 512, Attack 1024, Tail 512, W=480. Model regular
pre-join peak reference samples per branch 1024, finalized raw/
weight queue 480. Actual EOF and implementation peaks pending.
Reference queue limit 4096 samples per branch; existing mixer/front
bounds retained. Pitch uses one retained latest completed row.
These are input dependency/availability predictions, excluding
compute, transport, external event acquisition and device buffering.
Warmup before acoustic evidence is available remains unchanged;
40 ms is not time to first possible active correction.
Potential increased per-second analysis count due to smaller hop
may offset cost savings; measure, do not assume speedup.

## Verification

Five new integration tests compare an independent full-buffer oracle
of the NEW spectral formulas and protective weights, exact PCM
fragmentation (1/137/512), dry identity, genuine difference from D,
first-output schedule, short/partial EOF, long rolling watermark,
missing completeness and invalid input. The arithmetic readiness
model was executed locally; the actual DSP test suite and physical
export have not been executed here. The user must stop on any red.
Expected 97 tests (92 prior + 5), assuming unchanged suite.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[5678]_*.py' -v

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m88_compact_ade.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --baseline .audit/voice-aec/M8-strong-listening-001 \
      --out .audit/voice-aec/M8-compact-listening-001

    cd .audit/voice-aec/M8-compact-listening-001
    sha256sum -c SHA256SUMS
    pw-play R5_voice_clicks_holdout/A_original.wav
    pw-play R5_voice_clicks_holdout/D_engine_strong.wav
    pw-play R5_voice_clicks_holdout/E_engine_compact.wav
    cat report.json

A/D copied byte-for-byte after verifying accepted local checksum
manifest and original pinned capture; E only recomputed. Compare
R4 for voice and R2 for keyboard as needed. Same gain, no normalization.
Report aggregates timing and counts; peak_reference_samples_per_branch
is not the old residual PCM queue metric. Local checksums are not
trusted signatures. No fresh independent recording, no actual live
clock/watermark mapping, device deadline or Super+C teardown.
No capture, playback, persistent settings, services or background
work by exporter. If E sounds worse, retain D and investigate temporal
median and raw-reference coupling independently.
