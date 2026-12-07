# M9.1d — finite physical capture through E to a virtual source

## M9.1c checkpoint
Operator supplied terminal screenshot showing 960000 bytes from the
independent consumer configured for 480000 mono S16 samples at 48 kHz.
This establishes receipt of the requested byte count. The bridge's
internal JSON, exact sample identity, tail/fault counters and removal
of the node were not supplied. M9.1c remains partially verified.
Preserve the dry bridge binary and source as the latency baseline.

## Scope
New supervised native client owns physical capture and a temporary
Audio/Source cuewire-m91-e-source (CueWire E (dry validation)). Same
explicit physical Node serial, no fallback/reconnect/move requested.
No device default or global quantum/rate changes; check actual default
before/during/after. Source exposes real microphone audio to connected
consumers. Select only the intended local consumer.

Native callbacks share one main loop without RT_PROCESS. After first
source request, send contiguous PCM packets to Python over stdout
(redirect diagnostics to stderr). Python feeds the existing
SparseCompactStream strong profile with no event advance; no keyboard
is opened and correction is not authorized. ReturnShadow checks every
returned sample against original PCM before returning it to C. Both
directions use CWP1 uint32 LE count, uint64 LE start, <=512 PCM16 frames
per packet. Nonblocking atomic writes <=1040 bytes, each anonymous
pipe capacity verified <=8192 bytes. Native validates returned indices
and lengths and uses the existing 8192-frame ring. Outstanding captured
but unpublished PCM also capped at 8192 frames, including a bounded
per-coordinate timestamp table. Invalid data, full pipe, bad graph
coordinate, unsafe input, or post-start underrun stops the session.
No live dry fallback in this integration, no reset/restart or hidden
resampling; the offline M8.9e fallback is not yet integrated.

Startup: explicit EMPTY zero buffers only before first PCM publication,
at most eight requests, reserve 1024 returned frames beyond first
request. The reserve is provisional and may increase latency. Native
pre-arm capture is discarded; pending tail at consumer disconnect or
timer is counted, not played. Supervisor finishes E after native
exit, verifies terminal samples, but does not publish to a closed
source. A closed return pipe during shutdown is permitted only with
subsequent successful native exit and full input/engine verification.
Separate counters distinguish sent input, Python verified output,
Python frames written to return pipe, C frames received and C output
frames queued to PipeWire. These are not consumer-side PCM identity
checks.

Measure publication_age_min_ns and publication_age_max_ns from the
CLOCK_MONOTONIC observation before packetizing a captured buffer to
the time just after queueing the corresponding output PCM to PipeWire.
All samples in one input buffer share that observation. This is
observed software residence time, not an ADC-to-consumer latency.
Expected publication_age_count equals output_pcm_frames on success.
Do not add graph delay ticks to this number and call the sum a
measured end-to-end delay. The target 50 ms has not been achieved
or verified.

One foreground Python supervisor, one native child, same process
group, no shell or daemon. Native verifies expected parent and sets
PR_SET_PDEATHSIG=SIGKILL before connecting; finite timer and alarm
retained. Supervisor kills/reaps outstanding child on exception.
No guarantee against a hung supervisor until external kill; Super+C
and real native parent-death cleanup still untested. No WAV files,
speaker output, keyboard input, default-device changes or resident
services.

## Verification
Four new Python unittest methods passed locally in 1.784 s, using
the exact new Python files and a local reproduction of the existing
PacketDecoder/DryShadow dependency definitions. Tests include 51200
samples sent and returned exactly through real Linux duplex pipes
with a fake native subprocess and identity engine, failure exit,
wrong PCM rejected before write, full pipe, closed pipe and terminal
tail not published. Not a real E/native integration test.
New supervisor and tests verified against Git blobs
a57e101abbf0155b6fdc994f0d79e50785b3cf1c and
ff71c70d32c85ccc6df1c09da0e9aff09baa72bc.
Native source blob ce216801deacfd61f56b2e70d69365a0d5ecf56e.
Native source not compiled locally (libpipewire headers absent).
Expected eleven M9.1 Python tests on Arch if previous seven unchanged.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m91_*.py' -v
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m91_pw_e_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-e-bridge
    ~/.venvs/cuewire-voice-lab/bin/python tools/voice_m91_e_bridge.py --bridge .audit/m9-native/pw-e-bridge --serial "$serial" --seconds 120

Resolve fresh physical Node serial before launch. In separate terminal
resolve exact Node name cuewire-m91-e-source, class Audio/Source.
Use same explicit pw-record 480000-sample byte-count test as M9.1c,
without fallback, bounded timeout, stream-local latency=1024.
No private speech. Return both JSON reports and consumer byte count.
Verify default unchanged and temporary node removed; no other
processes or device changes. Require no faults, exact_pcm=true,
input_samples=output_samples=native input_frames, and
output_pcm_frames <= returned_frames <= returned_to_pipe_frames
<= input_frames. Native input_frames=output_pcm_frames+unpublished_tail_frames.
Published PCM and startup silence counts are separate; consumer count
can include startup/graph buffering and is not a full identity proof.
Next compare actual residence time with dry baseline, investigate
transport budget and independently test process-tree teardown.
