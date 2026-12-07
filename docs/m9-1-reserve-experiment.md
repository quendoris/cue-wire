# M9.1e — isolate startup reserve cost

M9.1d operator report: native and supervisor ok=true; fault=null.
120.009248937 s wall, 5586944 input and exact verified E output
samples, 10912 capture packets, 21824 E output blocks. Correction
disabled. Native input/output graph buffers 1024 frames; no buffer,
flagged-input or clock faults. Native published PCM 5582848 frames,
returned frames 5584128, Python return pipe writes 5584640.
Terminal accounting: 2304 verified not returned + 512 written but
not received + 1280 received but not published = 4096 terminal
unpublished input frames. Native timed out; consumer_left=false.
Prearm discarded 161792 frames. Startup silence 5120 frames in
five blocks. Ring peak 2560 of 8192 frames. Publication age count
5582848, min 84771223 ns, max 86099539 ns. Service total
46424632439 ns, max 11690877 ns across 10912 calls. Independent
consumer previously reported 960000 bytes. This is exact PCM inside
E, not independent downstream identity or end-to-end delay.
Node removal and default-device postcheck not separately reported.
No audio or event details committed.

The observed software residence is approximately four 1024-frame
graph cycles. First isolate the additional startup reserve.
BRIDGE_RESERVE can now be overridden at compile time. Default
1024 remains unchanged. Build a separate reserve-zero E bridge;
no DSP changes, no keyboard input, no settings changes. Startup
still requires a complete requested output block. All post-start
starvation, overflow, coordinate and pipe failures remain fatal.
Zero reserve is an experiment, not a recommended live default.
If the scheduling phase permits one earlier publication cycle,
residence may decrease by about 21.33 ms. No guarantee. Keep
consumer latency request 1024 and check observed input/output
buffer sizes before comparing. If either size changes, do not
attribute all differences to reserve alone. Later compare smaller
stream-local latency requests separately; graph scheduling may
change temporarily while a stream is active. No force-quantum
or persistent configuration change.

Build original ring selftest with default reserve and build separate
native binary with -DBRIDGE_RESERVE=0. Existing native and Python
binaries remain unchanged. The native report includes
startup_reserve_frames. Run existing supervisor against alternate
binary for 120 s, same explicit physical serial, same consumer
480000-sample byte-count test and latency=1024. Collect both JSON
reports, consumer count and post-exit device check. Native and
supervisor success, exact_pcm, and terminal count consistency
required. Do not ignore a failure. No tests run on the native
hardware by the assistant. 50 ms full-path target not demonstrated.

## Local ring verification

Reconstructed header verified by Git blob
0b97e0c5c2609a6d64a3699ddc39dab99e2de604. Default selftest
passed with -Wall -Wextra -Werror. Zero-reserve test passed with
same warnings and UBSan, 1024000 input/output frames exact,
wrapped source offset, ring peak 1024, starvation fault latched.
Test committed as tests/voice_m91_reserve0_selftest.c with adjusted
include path and explicit build guard. Run:
    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 tests/voice_m91_reserve0_selftest.c -o .audit/m9-native/reserve0-selftest
    .audit/m9-native/reserve0-selftest
No native PipeWire compilation or physical test performed locally.
