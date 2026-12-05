# M8.8c — immutable acoustic event cache and service timing

## M8.8b physical acceptance
Operator supplied successful M8.8b screenshot after
aceaa1a218fe5f2b21f8b8675bb7cbe7982fe631. 2127872 samples compared,
0 changed, max delta 0 LSB, all three accepted D WAV scenes exact.
Early vs Ready compute 29.286143844015896 / 28.896159996977076 s;
weight tap 4608 -> 4352, residual queue 6144 -> 5376, pitch 23 -> 22.
Base nonzero weights 159816, residual changed 151778, changed vs raw
154701. No overflow bypass or unsafe analysis. Six events after final
watermark. Separate regression console not supplied. No raw report,
private audio, or individual event data committed.

## Dependency frontier
For the accepted 256-aligned readiness schedule, HPSS requires input
through output block end + 4096 and Tail requires base PCM through
block end + 5120. Their serial dependency budget is 9216 samples
(192 ms) beyond block end, before the 240-grid arrival rounding.
This is a structural sufficient horizon for the current generic
scheduler, NOT a universal information-theoretic lower bound.
Zero-weight regions and window endpoints may permit special shortcuts.
The model's first 256 output samples need 9600 input samples (200 ms).
Substantial guaranteed latency reduction will likely require redesign
of spectral dependencies and another listening comparison. This step
does NOT reduce that schedule or alter any filter, coefficient or mask.

## Exact cache
The existing event mask recomputes a fixed peak search for overlapping
1 ms output blocks. Memoize the original _bounds result by aligned
anchor once all required evidence watermarks have arrived. Regular
emission guarantees received >= b+PRE+SEARCH; an overlapping event
has c < b+PRE. Thus its search window is complete. While c+POST>a
for current block start a, every required row t satisfies
t>c-SEARCH>a-POST-SEARCH, so the original retention rule cannot have
discarded it. Missing and unknown rows cannot be replaced later.
Duplicates at the same anchor share the cached decision, but the
original overlap loop, ordering, veto, arithmetic and output remain
unchanged. Entries expire at anchor+POST <= cursor, at most 4096
entries, cleared at finish. No adaptive tuning, device access or
persistent background work.

## Local checks
The original mask file was reproduced byte-for-byte (Git blob
6d358ded35b234dfc0b3ce1a8b138203ccf9cfa3); new cache and timing
module blobs match local files. Isolated mask test with 833 blocks,
duplicate anchor, overlap, unknown/missing row, rejected and confirmed
events: exact status and mask equality; 422 bounds calls, 4 actual
evaluations. Thirty-two seeded rolling-watermark trials of 1000
blocks each, with random anchors and explicit missing rows:
32000 exact block comparisons, 91334 calls, 981 evaluations.
Timing-summary integer arithmetic checked with synthetic inputs.
Local used only the relevant clock arithmetic and Evidence tuple,
stubbed parent cascade classes. No local full DSP test or physical
replay. Four regression tests in repository are pending on Arch.

## Profiling
Offline timed subclass wraps advance and push, adds both service times
per nonempty input chunk. Measures nearest-rank p50/p95/p99 and max,
count of calls over nominal chunk duration, actual raw input watermark
of first regular output, and finish duration separately. For nominal
service budgets, simulated debt is max(0, prior debt + service -
chunk duration), evaluated in exact integer ns*48000 units; report
peak/final debt rounded upward to ns. This is a workload simulation,
not a real device deadline or end-to-end delay. Excludes external
event selection, input/output copying by replay, real transport,
OS audio scheduling and idle pacing. Audit runs ready then cached
once in that order; timing variations are not controlled benchmarks.
Wrapper retains durations/sizes offline only, not part of bounded DSP.
Aggregate JSON only, no per-event trace or new WAV.

## Verify
    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[5678]_*.py' -v

Expected 92 tests (88 previous + 4) if unchanged; stop on red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m88_cached_compare.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-strong-listening-001 \
      --out .audit/voice-aec/M8-cached-profile-001

Require exact full-recording Ready/Cached PCM and all D scenes.
Then assess per-call service budget. Next: shorter-dependency spectral
candidate and same-source A/B followed by independent capture, clock
calibration, actual device deadlines, PipeWire and Super+C teardown.
