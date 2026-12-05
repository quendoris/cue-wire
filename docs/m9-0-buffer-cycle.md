# M9.0b — native buffer cycle timing

## M9.0a acceptance
Operator's screenshot after 916380b74cbdb750fb54f05d60878e3640ed29df
shows successful native PipeWire 1.6.11 capture through a freshly
resolved object.serial. 1396 buffers and 1429504 frames, all 1024
frames, application mono PCM16 at 48000 Hz. All 1396 graph time
queries valid; no errors, repeated/backwards ticks or rate changes.
Graph rate 1/48000; delay 1056 ticks (22 ms); queued and buffered zero.
Query span 79..4309 ns, callback minus graph now 39338..572949 ns.
No SPA_META_Header in any buffer despite successful request call.
Timed exit, no failed flag. This accepts native connection and
metadata diagnostics only, not physical clock calibration or DSP.
No audio payload read or retained. No raw timestamps or device
identity committed.

## New paired diagnostic
See https://docs.pipewire.org/structpw__buffer.html and
https://docs.pipewire.org/structpw__time.html .
pw_buffer.time for capture is the cycle time when the buffer entered
the stream queue, comparable with pw_time values. It is NOT a
hardware sample acquisition timestamp. Pair that value with graph
now/ticks/size and callback CLOCK_MONOTONIC. Compare adjacent
observations at nominal graph rate 1/48000; check tick difference
minus previous buffer length, graph/queue cycle step residuals
(delta_ns*48000 - previous_frames*1e9) and buffer size vs current
graph quantum's available sample count. Report signed minima/maxima,
counts and mismatch counters only. These comparisons test a
one-buffer-per-cycle hypothesis, not a proof that a nonzero
residual is a physical xrun. Break adjacency on missing/invalid
metadata, failed time query, empty buffer or discontinuity flag.
No assumption that graph time and buffer cycle necessarily coincide.
Exact signed intermediate arithmetic uses __int128, checked before
int64 conversion. Retain previous observation and constant-size
aggregates. No event capture, payload reads, DSP or routing edits.
M9.0a source unchanged; separate executable. Same explicit target
and finite foreground lifecycle. Actual process-tree termination
and physical clock offset/drift calibration remain unverified.

## Local test and execution
Standalone header selftest compiled and passed with
cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror.
Tests nominal steps, exact 1 ns residual, tick and size mismatch,
repeated metadata, invalid time/rate, adjacency break and overflow.
Verified Git blob 6b721bcb8405baa2538affc6889025ac7f60279e matches
local tested header. Native branch not compiled here: missing
libpipewire-0.3 development package in this environment.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_CYCLE_SELFTEST tools/voice_m90_cycle.h -o .audit/m9-native/cycle-selftest
    .audit/m9-native/cycle-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m90_pw_cycle_probe.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-cycle-probe

Resolve the same explicit physical source from a fresh pw-dump
as in M9.0a-r1. Do not reuse an assumed object ID or serial.
Run new executable with serial and duration 30. Report aggregate
JSON. No speaking or typing necessary. Next: if graph alignment
consistent, investigate physical event/audio calibration with
independent observations. No assumption of physical sample accuracy
from cycle consistency alone. Still live_ready=false.
