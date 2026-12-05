# M8.9a — finite paced compact E replay

## M8.8d listening checkpoint

Operator provided a successful compact replay screenshot after
3f0457eda4add5152b4f9c880318987229ae49ab and reported that the
difference in sound is barely distinguishable, keyboard sounds remain
clearly audible, and noise is almost absent. Accept E as the primary
low-latency candidate, retaining D as the high-context reference.
This is subjective same-source listening, not independent validation
or a quantitative general noise suppression claim.

E replay: 2127872 samples, 24.592329284991138 s compute, 159816
nonzero base weights, 154241 changed vs raw, 151983 residual changes,
zero overflows and base samples outside residual range. Peak finalized
weight queue 1536, reference positions per branch 1536, pitch rows 1.
4156 input calls; first output at 2048 input samples. Service p50
5584616 ns, p95 8411232 ns, p99 9895837 ns, max 16295883 ns,
29 over-budget calls, simulated peak debt 28428185 ns and final
debt zero. Event bounds calls/evaluations 35434/223, peak cache 6,
six events after final replay watermark. Compared with prior D Cached
run (27.489118378027342 s, 41 over-budget calls, 11598547 ns peak
debt), most metrics improved, but peak debt increased. Separate runs
are not controlled benchmarking. No separate regression console or
checksum verification supplied. Private audio and event data not
committed. E math and old modules unchanged.

## Paced protocol

Finite foreground process reads the same pinned local PCM and
anonymous event list. Input block ending at sample n becomes available
at origin_wall + ceil(n*1e9/48000) ns, with absolute monotonic clock
waiting (no cumulative sleep drift, no catch-up drops).
For each available block seal the calibrated anchor watermark n,
not the previous offline n+PRE. Only anchors strictly below n
are passed. This is idealized already-calibrated event acquisition
from a pre-recorded list, NOT actual hardware event acquisition,
clock drift characterization or transport jitter.

After each output block is copied into the result, record its
availability against its first sample position a. Deadline miss at
budget B iff (now-origin_wall)*48000 > a*1e9+B*1e6*48000.
Report regular and EOF counts, samples and delay distributions
separately for 60/80/100/120 ms fixed budgets. Equality at a deadline
is on time. No playback, simulated underrun concealment, fake silence
or resampling. This measures PCM readiness, not roundtrip latency.
Input start lateness, per-call service including event selection and
output collection, and finish time are separately measured. Aggregate
timings kept in memory during finite replay; not a resident logger.
OS sleep and scheduling variability included, real device buffering
and acquisition excluded. No hard-real-time guarantee.

Audit runs paced first, then the unpaced original E replay and demands
exact PCM across the whole record, matching counters, and all three
previously accepted E WAV scene fragments. Source and accepted E
local manifest/checksum consistency checked before and after.
Only private aggregate JSON and its SHA256SUMS are written; no WAV
export or overwrite. This is a finite file-driven integration step,
not yet bounded live transport. Ctrl+C uses normal foreground Python
interruption; Super+C and process-tree teardown not yet validated.

## Local checks and Arch verification

Pacing module Git blob ef5ac8bd5be229ba734477eadcf9a1589073e02e
matches the locally executed source. Three standalone checks passed:
integer release/deadline boundary, fake-clock backlog and exclusive
event boundaries. Real monotonic-clock 4800-sample dry passthrough
run: 100160954 ns wall time, 10 input calls, exact PCM, no missed
60-ms deadlines. This is a dry timing-harness sanity check only,
not E performance. Four new regression methods include an actual
CompactStream comparison with fake clock and no future event seal;
that integration and actual physical paced audit remain unexecuted
locally. Expected 101 tests if previous 97-test suite unchanged.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v

Stop on any red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m89_paced_audit.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-compact-listening-001 \
      --out .audit/voice-aec/M8-paced-audit-001

    cd .audit/voice-aec/M8-paced-audit-001
    sha256sum -c SHA256SUMS
    cat report.json

Require zero LSB and all E scenes exact; timing is diagnostic, not
silently treated as acceptance. Select initial device buffer after
inspecting deadlines and measuring actual transport. Next: independent
new physical capture, live monotonic/sample mapping with explicit
completeness and fault bypass, finite PipeWire loop and teardown
validation. No device accesses, background services, auto-start,
or persistent setting changes in this step.
