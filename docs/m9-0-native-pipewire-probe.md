# M9.0a — native PipeWire metadata-only capture diagnostic

Operator reported the M8.9f regression suite green after
e1ca49532cc3438e5ea531ef42f00c42382c2c27 (127 expected tests).
No changes to accepted E, clock arithmetic, or playout queue.

## Scope

First actual PipeWire client for this research path. Native C, a finite
foreground process, explicit ALSA input node name (alsa_input.*), no
virtual source, no DSP, no input event acquisition. Request mono S16_LE
48 kHz application format. The actual hardware rate, channel conversion,
resampler and graph quantum may differ; no forced graph quantum/rate or
exclusive access. Temporary capture link is created by the session
manager; request no fallback or reconnection. No changes to default
devices, user configuration, system services or startup. Existing
session manager behavior must be verified on the actual machine.
Do not run as root.

Consume/requeue buffers without reading the PCM payload; retain only
constant-size aggregate counters, minima/maxima and previous metadata.
No waveform, WAV, event identity, raw timestamp series, or device name
in the JSON. PipeWire may use its own internal threads, but the probe
does not spawn child processes or run a resident service. Normal
SIGINT/SIGTERM quit, finite timer (5..60 s including connection),
additional process alarm after duration+5 s. This is not a verified
Super+C or hard-real-time teardown contract.

## Timing semantics and sources

https://docs.pipewire.org/structpw__time.html
https://docs.pipewire.org/group__pw__stream.html
https://docs.pipewire.org/structspa__meta__header.html
https://docs.pipewire.org/page_man_pipewire-props_7.html

pw_time is graph-driver timing, not a proof of physical sample
acquisition time. Read pw_stream_get_time_n around CLOCK_MONOTONIC
timestamps; report query span, age of graph update, rate changes,
non-increasing ticks, delay in graph ticks, queued raw units and
buffered frames. The header PTS is presentation time; explicitly
request SPA_META_Header metadata at format negotiation and count
missing/invalid/zero PTS, discontinuity flags and nonincreasing PTS.
For adjacent valid, increasing PTS (not across missing/discontinuous
metadata), report exact integer step residual
(delta_pts_ns * 48000) - (previous_buffer_frames * 1000000000).
This tests nominal PTS step consistency, not physical drift. The
reported callback-minus-PTS difference is labelled unverified domain;
do not call it device latency. Missing metadata and time query errors
are diagnostic outcomes, not silently substituted sample anchors.
No actual ClockMap anchors or event watermark are generated.

The capture timer's ok flag only means the finite diagnostic obtained
nonempty PCM buffer metadata and terminated without its fatal errors;
it does not certify continuous capture, time metadata, clock rate,
physical acquisition, deadline stability or live readiness.

## Verification and execution

Standalone C selftest of the reproduced statistics code compiled
locally with GCC-compatible cc, -std=gnu11 -O2 -Wall -Wextra -Werror.
Assertions for exact nominal/residual PTS, missing metadata,
discontinuity, repeated PTS, graph rate changes, equal/backwards ticks,
query span and invalid graph rate passed. Local environment lacks
libpipewire-0.3 development headers/pkg-config entry. The PipeWire
branch itself has NOT been compiled or run here. Source blob
2d8ad024620e61e1cc09c7005f9c7b4166911464. Build on Arch before running;
stop on compilation error. No new Python unittest methods.

    cd /data/cue-wire
    git pull --ff-only
    umask 077
    mkdir -p .audit/m9-native
    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_SELFTEST \
       tools/voice_m90_pw_probe.c -o .audit/m9-native/pw-probe-selftest
    .audit/m9-native/pw-probe-selftest
    pkg-config --modversion libpipewire-0.3
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m90_pw_probe.c \
       $(pkg-config --cflags --libs libpipewire-0.3) \
       -o .audit/m9-native/pw-probe

List sources (read-only); choose the existing physical USB headset
input by its actual node.name. No automatic default target selection.

    pw-dump | python3 -c 'import json,sys; print("\\n".join(p["node.name"] for x in json.load(sys.stdin) if (p:=x.get("info",{}).get("props",{})).get("media.class")=="Audio/Source" and p.get("node.name","").startswith("alsa_input.")))'

Then in Bash:

    read -r -p 'Physical input node.name: ' target
    .audit/m9-native/pw-probe "$target" 30

Paste aggregate JSON only. No need to speak or type during this probe.
If no source listed or libpipewire headers missing, stop and report the
error; no package installation or system settings edit performed by us.
Next use the actual metadata to determine whether a reliable mapping
can be calibrated, then investigate anonymous event acquisition and
explicit completeness, independent consumer and capture ownership,
physical test and process-tree termination. Live correction stays off.

## M9.0a correction: explicit registry serial

Operator's first native build ran on PipeWire 1.6.11, but WirePlumber
reported "defined target not found" before any callback or PCM buffer.
The screenshot shows the requested ALSA analog input in Sources, ID 59
at the time of inspection. No native timing evidence obtained.
Possible default-target following interaction, not established cause:
https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/settings.html
The probe now accepts a decimal object.serial as well as the existing
ALSA node.name and requests node.dont-move=true, retaining dont-fallback
and dont-reconnect. Resolve serial from a fresh registry snapshot by
exact name and Audio/Source class; never substitute the transient object
ID, guess a serial, or select another device. Numeric argument itself
does not prove the object is physical. The new code requires rebuild;
native execution and revised selftest pending on Arch. No global policy
changes. Do not mark M9.0a accepted until actual buffer metadata arrives.
