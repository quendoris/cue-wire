# M9.1b — temporary native virtual source, synthetic verification

## M9.1a accepted real-capture checkpoint

Operator supplied screenshots after 2770d3385d329d6c46509463d0fa688c7be5f41d.
Five Python tests passed on Arch in 0.031 s. Native capture ok=true,
1405 buffers of 1024 frames, 1438720 PCM frames, 2810 packets, no
pipe faults, rejected PCM, graph breaks or unsafe amplitude. One
graph epoch. Python dry shadow ok=true, exact_pcm=true, same 1438720
input/output samples, 5620 output blocks, first output input count
2048, raw comparison peak 2304 samples, decoder peak 2080 bytes,
pipe capacity 8192 bytes. Service calls 2810, total 6498928521 ns,
max 5951311 ns; wall 30005253763 ns. No active weights or spectral
analysis/synthesis calls after initialization. This accepts the real
capture-to-E dry integration, not active correction or a measured
end-to-end latency. No audio or individual event data committed.

## Source registration and transport check

Separate finite foreground C client creates a temporary Audio/Source
using PW_DIRECTION_OUTPUT, MAP_BUFFERS, no AUTOCONNECT or RT_PROCESS.
Node name cuewire-m91-test-source, description CueWire TEST
(synthetic only), priority.session=1, node.virtual=true and
node.autoconnect=false. No explicit default or persistent policy
change. WirePlumber can still apply its own policy; inspect actual
default before/during/after and stop if it changes. Do not select
the test source in applications other than the explicit verifier.
No microphone opened, no event acquisition, no speaker playback.
10..120 second timer and independent process alarm, normal signals
quit and destroy stream. No child processes.

Produce exact little-endian PCM16 mono 48000 Hz diagnostic pattern
x[i]=(i mod 1021)-510. This deliberately synthetic low-amplitude
pattern is not live input or underrun concealment. Honor requested
frames within allocated buffer and 8192-frame cap. Zero requested
uses min(cap,1024), count this and clipped requests explicitly.
No-buffer or invalid negotiated format stops. Registration alone
can succeed without any consumer; require generated frames and
separate receiver success for full test.

Extend existing shadow supervisor with opt-in --test-source-pattern.
The independent verifier permits arbitrary initial pattern phase
then requires exact sequence from every received PCM block,
without resync, threshold or normalization. Existing E dry identity
check remains active. Pattern period 1021 means a loss/repeat of
an integer number of complete periods cannot be ruled out by the
pattern alone; existing capture coordinate checks complement it.
Graph format conversion, startup silence or rate mismatch can cause
failure; do not silently forgive them. No raw PCM storage or pattern
trace export. Existing native capture only accepts an explicit
serial and retains its graph consistency checks. Select the test
source by exact node name and Audio/Source class from current
registry. This test does not send physical microphone PCM to the
virtual source; that is the next integration after source lifecycle
and exact transfer work. No assumption about full audio latency.

References:
https://pipewire.pages.freedesktop.org/pipewire/page_streams.html
https://pipewire.pages.freedesktop.org/pipewire/audio-src_8c-example.html
https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/priorities.html

## Verification

Locally compiled the reproduced C generator/selftest portion
with -std=gnu11 -O2 -Wall -Wextra -Werror: 4097 frames, contiguous
versus split at 137, exact bytes and independent formula assertions.
Full native PipeWire translation unit not compiled here (headers
unavailable). Seven Python tests passed locally in 2.079 s:
previous five and two new pattern tests (four initial phases,
fragmentation, discontinuities, invalid inputs). Test source
verifier and shadow source Git blobs match local files:
d91484b1c92754dafede2cb843eb1ea7289918b5
9b6112456b12d4ab2e0a246717f85ab6f1d43cf0.
Python subprocess integration uses fake capture and identity engine
in local tests, not actual PipeWire/E.

    cd /data/cue-wire
    git pull --ff-only
    ~/.venvs/cuewire-voice-lab/bin/python -m unittest discover -s tests -p 'test_voice_m91_*.py' -v
    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_SOURCE_SELFTEST tools/voice_m91_pw_test_source.c -o .audit/m9-native/source-selftest
    .audit/m9-native/source-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m91_pw_test_source.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-test-source

Before start inspect wpctl status -n; launch source for 120 s
in terminal A. In terminal B inspect wpctl status -n (default
must stay the same); resolve current serial for exact node name
cuewire-m91-test-source, then run shadow using existing pw-capture,
--seconds 15 --test-source-pattern. No fallback to physical mic.
Stop source with Ctrl+C after receiver finishes. Inspect wpctl
status -n again; node must disappear and default remain unchanged.
Send aggregate source/receiver JSON and whether default/cleanup
checks passed. Do not change routing or permissions. Super+C
process-tree termination still untested; no live correction.


## M9.1b-r1: registry selection and startup neutral buffers

The operator's registry dump showed matching node.name/media.class on
both the client and the Node. Select type PipeWire:Interface:Node
explicitly; use its current object.serial, not the client serial or
transient object.id. The next run reached the synthetic source:
source streaming=true, 67 buffers of 2048 frames, 137216 generated
frames, no buffer/request faults. Receiver stopped at its first
2048-frame buffer, flagged_chunks=1, ingest_frames=0, pipe_faults=0.
The combined flag counter does not identify EMPTY versus CORRUPTED.
Source exited after manual interrupt. Registration and graph connection
observed, exact PCM transfer not yet accepted. Observed virtual graph
buffer length 2048 (42.667 ms nominal); no global rate/quantum changes.

Capture revision 07ddf976fb3bee6ebc04dc9397ffa816dce05c99 adds raw
fatal chunk/header flag values to aggregate diagnostics. Compile a
separate test receiver with -DCUEWIRE_TEST_SOURCE_RECEIVER. It can
discard at most eight initial nonzero-size, structurally valid chunks
whose flags equal SPA_CHUNK_FLAG_EMPTY, with no corrupted/discontinuous
header, strictly before first accepted PCM. Skipped buffers/frames
are counted separately, not forwarded, not included in accepted
frame coordinates or cycle/ingest statistics. No payload read for
these chunks. Corruption, invalid sizes, any fatal flags after first
PCM, and excess startup EMPTY remain fatal. Ordinary capture builds
do not enable this exception. Use test build only with explicitly
resolved synthetic source node; macro is not a registry identity
check. Pattern verifier unchanged. This tests contiguous accepted
suffix, not full startup continuity. No silence insertion or
post-start resynchronization. Existing source binary unchanged.

Locally executed a reproduction of the decision helper with
-Wall -Wextra -Werror and UBSan over 576 combinations of enabled,
accepted, skipped, chunk flag and bad-header predicates; exactly eight
allowed cases. Added seven assertions to actual capture selftest.
Native translation unit and repository selftest not executed locally.
Build on Arch:
    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_SELFTEST tools/voice_m91_pw_capture.c -o .audit/m9-native/capture-selftest
    .audit/m9-native/capture-selftest
    cc -std=gnu11 -O2 -Wall -Wextra -DCUEWIRE_TEST_SOURCE_RECEIVER tools/voice_m91_pw_capture.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-test-receiver

Use the new receiver with shadow --test-source-pattern against the
same synthetic source. Do not overwrite or use it for the physical
capture executable. Inspect startup_empty_buffers, fatal flags,
exact pattern and dry equality. If transfer fails, keep strict checks;
diagnose the actual flag or pattern discrepancy. No routing changes.
Reference: https://docs.pipewire.org/group__spa__buffer.html
