# M8.9e — bounded PCM playout and explicit fallback

## Accepted M8.9d checkpoint

Operator supplied a physical paced report after f2077cae842ff91abf9d9a12cae38ad9715bbeff.
Fixed and sparse match all 2127872 PCM samples and three accepted E
scenes, maximum 0 LSB. Analysis calls 33250 -> 5003; synthesis
49875 -> 5908. 740 active tiles, 7572 dry tiles. Sparse peak raw
history 3456 samples, spectral cache 56 entries, pitch history 13 rows.
Service p50/p95/p99 fixed 5.190859/12.202169/16.566266 ms,
sparse 2.457994/6.260569/8.622869 ms. PCM availability p99
102.290161 -> 55.725508 ms, max 164.746576 -> 70.908617 ms.
Regular misses at 60/80/100/120 ms: 744/231/90/41 -> 20/0/0/0
out of 8306 blocks. Six EOF blocks with no misses in either run.
Sparse first output 43.822053 ms. No overflow or unsafe analysis.
Single sequential comparison, not a worst-case guarantee or
physical device latency. Separate regression console not supplied.
Private audio, event times and raw report are not committed.

## Transport boundary

The new PlayoutQueue is independent of the DSP. Single owner;
not thread-safe and not a device callback. Two preallocated int16
rings of 8192 sample positions each, 32768 bytes total PCM payload.
No unbounded sample queue. Each input stream has a monotonic absolute
sample cursor. Raw must exist for a tile to be emitted. Wet publication
must be contiguous and cannot exceed acquired raw. At playout, choose
the complete wet tile if available; otherwise use the entire raw tile.
Late wet prefix is discarded, never played at another coordinate.
Already ready wet samples in an incomplete tile are also discarded.
Coordinate gaps, raw starvation, overflow and incomplete raw drain
latch a fault; invalid argument shape/type raises ValueError.
No zero fill, replay, resampling, gain changes or clipping.
A DSP-to-raw switch is abrupt; acoustic acceptability and any
future transition smoothing still require investigation. Actual
independent capture, DSP worker and device consumer are not implemented.

Optional observer in paced() reports output coordinate, count and
relative monotonic completion time to the offline audit only.
Without observer previous call behavior is preserved. In the virtual
consumer, capture occurs at the nominal end of each 512-sample chunk;
playout at ceil(sample*1e9/48000) + budget in ns, with capture then
wet publication then render at equal timestamps. Relative to the
exact rational deadline ledger this rounding can differ by <1 ns.
Simulate 256-sample tiles at 60/80/100/120 ms and an 80-ms stress
case with an artificial 100-ms FIFO delay every 257 wet publications.
The simulated consumer is idealized and does not measure real output
callback timing, raw capture jitter, driver queues, or thread scheduling.
The audit retains the finite input, output and relative availability
trace in memory; only aggregate JSON is written, never the trace.
All output tiles checked against corresponding wet or raw PCM;
all dry samples accounted as late wet or discarded ready prefix once
the complete simulated wet stream has arrived.

## Local verification

Six unittest methods passed locally in 0.016 s with NumPy, including
actual ring wrap, odd-size capacity, partial wet tiles, stale arrivals,
fault latch, incomplete/invalid trace, EOF, exact deadline tie,
fake-clock observer integration and synthetic delay/recovery.
Test signal 24017 samples, 94 tiles at 80 ms: all 94 wet without
injected delay; with every 37th publication delayed by 100 ms,
37 wet and 57 dry tiles, 14592 exact raw samples substituted,
14592 late wet samples discarded, no loss or duplicate coordinate,
peak raw queue 3840 samples in both runs. This is not the physical
capture experiment. Local source/test/observer blobs verified:
19b4d19ba27ec9eaaad89a2d245444d89e03e0aa,
66ddb63dd5f806ae278c2fce8ed799975b4560a0,
2e228ed5e4032c084a42e6c057976fd5305f3618.
Full suite and physical playout audit pending Arch. Expected 121
tests if prior 115 unchanged.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v

Stop on red.

    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m89_playout_audit.py \
      --capture .audit/voice-aec/M6-physical-events-001 \
      --alignment .audit/voice-aec/M6-physical-event-alignment-001/m6-physical-event-alignment.json \
      --accepted .audit/voice-aec/M8-compact-listening-001 \
      --out .audit/voice-aec/M8-playout-audit-001

    cd .audit/voice-aec/M8-playout-audit-001
    sha256sum -c SHA256SUMS
    cat report.json

Require full fixed/sparse PCM exactness and accepted E scene equality.
Inspect normal dry counts; 80 ms is provisional, not a guaranteed
deadline. Stress must exercise both fallback and recovery, while
preserving the exact sample coordinate. No WAV export, device reads,
playback, settings edits, resident services or background work.
Next gates: bounded independent transport ownership, real clock
mapping/anonymous event acquisition, manual PipeWire session,
independent physical capture and Super+C process-tree teardown.
