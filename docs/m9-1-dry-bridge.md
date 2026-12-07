# M9.1c — native dry bridge, physical input to virtual source

## M9.1b-r1 checkpoint

Operator supplied screenshots after 35abd0a17382aba9584e546292964f34bc73f732.
Native test receiver ok=true, 702 callbacks, exactly one initial
EMPTY chunk of 1024 frames discarded. 701 accepted buffers of 1024,
717824 frames, 1402 packets, no fatal flags, pipe faults, rejected
input or clock breaks. Graph/cycle time equal, one accepted epoch.
Python shadow ok=true, synthetic_pattern_exact=true, exact_pcm=true,
717824 pattern-checked input/output samples, 2804 output blocks.
Service total 5489803679 ns, maximum 11475999 ns, 1402 calls;
wall 15006184508 ns. Zero active masks or spectral analysis/synthesis.
This accepts exact synthetic transfer on the accepted suffix; the
periodic pattern is not proof against loss of complete periods.
Default source previously observed unchanged at registration.
Removal/default after this particular run not separately supplied.
No full physical latency or active correction established.

## Bridge design

One finite foreground native process owns two PipeWire streams on
the same main loop, no RT_PROCESS, child processes or Python worker.
Explicit physical input object.serial (resolve from fresh Node
registry, not Client; numeric validation itself cannot prove physical
identity), capture autoconnect with no fallback/move/reconnect policy
requests. New temporary Audio/Source cuewire-m91-dry-source, description
CueWire DRY (physical microphone, no DSP), priority.session=1,
node.virtual=true, no autoconnect. WirePlumber can still apply policy;
verify current default before/during/after. This source exposes actual
microphone audio to any application connected to it; use only explicit
local test consumer, no private speech. No speaker output, recording
file, keyboard access, gain change, global clock settings or autostart.

Capture opens when manually launched; before first source process
callback count and discard capture chunks without reading PCM values.
First output request arms the PCM ring. Store at most 8192 PCM16 frames
(16384 bytes), preserve exact little-endian bytes and order, including
wrapped capture chunks. Initial fill requires requested frame count
plus 1024 frames reserve. Until ready, emit explicit zero-filled EMPTY
startup buffers, at most eight requests; record them separately.
After first PCM output, never fabricate silence, duplicate or skip
samples to recover; ring starvation/overflow, flagged capture, graph
coordinate mismatch, unsupported format, request size or pipewire
buffer error stops session. Capture clock checks apply only after
arming; output graph scheduling may differ. No claim that bounded ring
ensures long-term rate matching. On normal stop, count queued but
unpublished tail instead of extending session. Consumer pause after
activation stops session. Finite 10..120 second timer plus alarm,
SIGINT/SIGTERM clean exit, no resident process. Hard Super+C teardown
not tested. Source may be visible before first usable PCM.

This is deliberately a raw transport baseline, not E integration
at output. Existing M9.1a shadow and E unchanged. Compare ring
behavior and consumer byte count first, then connect E and investigate
physical latency. The 1024-frame reserve is a provisional transport
parameter (21.333 ms nominal), not the full delay; the target of 50 ms
is not demonstrated.

## Verification

Actual local ring header compiled and selftest passed with
cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror, and separately with
AddressSanitizer and UndefinedBehaviorSanitizer. 1024000 input frames,
1022976 independently checked output frames across 999 blocks,
final remaining block consumed, exact ring wrap including input offset
2046 of a 2048-byte chunk, startup bound, overflow, starvation,
invalid alignment/size and fault latch. Git blob
9247653a0c88979511bf5cbb2a9336f38446bf16 matches local tested header.
Native translation unit not compiled locally (libpipewire headers
absent), no real microphone-to-source test yet.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DCUEWIRE_BRIDGE_SELFTEST tools/voice_m91_bridge_ring.h -o .audit/m9-native/bridge-selftest
    .audit/m9-native/bridge-selftest
    cc -std=gnu11 -O2 -Wall -Wextra tools/voice_m91_pw_dry_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-dry-bridge

In terminal A resolve current physical Node serial by exact
alsa_input.pci-0000_00_1f.3.analog-stereo name and Audio/Source class,
inspect wpctl status -n, then run pw-dry-bridge SERIAL 120.
In terminal B inspect default and resolve current Node serial for
cuewire-m91-dry-source. Connect pw-record explicitly, no fallback,
--raw --format=s16 --rate=48000 --channels=1 --channel-map=mono
--latency=1024 --sample-count=480000 - | wc -c, bounded by timeout.
Consumer requests stream-local latency, not persistent graph settings;
may affect scheduling during this session. Expected 960000 bytes
if exactly 480000 mono samples received, including startup silence.
Speak normally only if comfortable with actual microphone being
available to the explicitly connected local consumer. No audio
files or playback. Consumer count alone does not establish exact
physical PCM identity or audibility. Inspect report and ensure
output_pcm_frames>0, no fault, input=output+tail, ring peak <=8192.
Stop bridge with Ctrl+C if still running, verify temporary node
disappears and default unchanged. Send aggregate JSON and byte count.
Reference: https://docs.pipewire.org/1.6/page_man_pw-cat_1.html
and https://docs.pipewire.org/structpw__stream__events.html .
