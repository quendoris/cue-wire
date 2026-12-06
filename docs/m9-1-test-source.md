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
