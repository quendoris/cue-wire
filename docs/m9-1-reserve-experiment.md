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


## Physical checkpoint — zero reserve accepted for dry experiment

First attempted run expired without source streaming, so no latency
or PCM result. Second run supplied native and supervisor aggregate
screenshots: both ok=true, fault=null, exact_pcm=true, correction
disabled. Wall 120005370903 ns. Physical and virtual buffer sizes
1024 throughout. Prearm discarded 345088 frames. Input 5412864,
Python verified output 5412864, returned to pipe 5411072, native
received 5410304, native published PCM 5409792. Unpublished tail
3072 = 1792 not returned + 768 in return transport + 512 in
native ring. Startup silence 4096 frames (four blocks), reserve
0, ring peak 1536 frames, zero clock/flagged/no-buffer faults.
Publication age count 5409792, min 62342591 ns, max 65900269 ns.
Service 10572 calls, total 43722945529 ns, max 10990994 ns.
Compared to M9.1d max age reduced 20199270 ns (23.46 percent).
No active correction or full-path latency established. Consumer
byte count and post-exit default/cleanup not supplied for this
particular run. Native consumer_left=false; lifetime after consumer
disconnect is not yet verified.

## Next experiment — request 512-frame consumer latency

Use exactly the same reserve-zero bridge and supervisor, no rebuild
or DSP change. Same physical source, current virtual Node serial.
Only change pw-record --latency=1024 to --latency=512; retain
480000 sample target and explicit no-fallback policy. Requested
latency is a suggestion, not guaranteed graph quantum. Check native
input/output min/max frames, publication ages, startup/peak and
faults, exact_pcm and consumer byte count. If graph remains 1024,
do not claim a quantum improvement. If startup timeout or any
starvation/clock fault, preserve strict checks and inspect report.
No global quantum force or configuration edits. A smaller request
may temporarily change scheduling for other streams. Keep 50 ms
as full-path target, not a proven budget. Stop after the test and
verify nodes removed/default unchanged. Future steps: full-path
latency, bounded deadline fallback and Super+C teardown.


## 512-frame request — observed transition and starvation

Operator reports consumer byte count correct (960000). Native
ok=false, fault="source ring starvation or startup timeout", source
streaming=true. Input 483328, returned 480512, published 479744;
unpublished tail 3584, ring remaining 768. Startup silence 3072
frames in six blocks, reserve 0, ring peak 1024. Input/output min
512 max 1024. Publication age count 479744, min 52679608 ns,
max 64158983 ns. No flagged input, clock faults or no-buffer errors.
Supervisor failed, so complete exact-PCM verification not established
for this session. A post-consumer quantum increase is a plausible
explanation (768 frames can cover 512 but not 1024); failing request
size and exact transition time were not logged, so not proven.
Do not accept this run as stable. Repeat with the native timer
ending first: bridge 30 s, explicitly connected pw-record with
latency 512 and sample-count 2880000 (60 s), timeout 45 s, no
fallback. The consumer must remain attached until native stop.
The consumer may exit nonzero or need timeout after source removal;
report its status and byte count, do not require 960000 bytes in
this deliberately different protocol. Compare both native and
supervisor reports, actual quantum range and cleanup. No code change,
no extra reserve, no global settings. If starvation recurs during
active consumption, instrument failing request and ring occupancy
before deciding a remedy. The 50 ms full-path goal remains unverified.


## M9.1e-r2 — starvation during active consumption

Operator screenshot: native failed before timer, source streaming,
consumer_left=false. Input 31232, returned 28416, published 28160,
unpublished tail 3072. Ring remaining 256, unreturned 2816.
All recorded successful input/output blocks were 512 frames;
the failing request size itself was not recorded. Startup 3072
frames in six blocks, reserve 0, peak 1024. Publication age min
52392413 ns, max 53203746 ns, count 28160. No clock/flagged/no-buffer
faults. Consumer received 63488 bytes and exit 1, reporting target
not found, consistent with native node removal after failure.
The longer consumer target rules out its planned sample-count
completion as a necessary cause. No full exact-PCM result.
Investigate insufficient ready PCM, not simply consumer shutdown.

## M9.1e-r3 — partial reserve and diagnostic instrumentation

Keep E unchanged and no live correction. Native bridge reports the
last render attempt's requested frames, ready frames, sent minus
returned frames (including algorithmic context and transport),
pending parser bytes and whether PCM output was already started.
Also report first PCM ready count and minimum pre/post-render ready
counts over successful PCM render calls. Distinguish startup timeout
from post-start starvation. Counters are aggregate, no audio trace.
Native blob 51c7553732715df980c243bb75e3e1ba7ae4a0d4.
No alteration of the ring policy itself. Compile separate
BRIDGE_RESERVE=256 binary, preserving previous binaries. 256 frames
is 5.333 ms of nominal PCM; the startup threshold can delay the
first publication by an entire graph cycle, not exactly 5.333 ms.
Not a proven real-world fix. No inserted post-start silence,
no clock/routing changes, no automatic restart.

New standalone tests use the exact unchanged ring header blob
0b97e0c5c2609a6d64a3699ddc39dab99e2de604. Test source blob
5108ba517144cb6b4ddec5fd087276ae96e56cec verified after upload.
Both reserve 0 and 256 variants compiled and passed locally with
-Wall -Wextra -Werror, and separately with UBSan. Synthetic
512-frame requests with initially 512 then 256 ready frames
reproduce starvation for reserve 0. Reserve 256 waits one extra
request and passes 1024512 exact output frames with alternating
768/256 returned frames, then correctly faults when input stops.
This is a constructed schedule, not a replay of actual PipeWire
or a bound on DSP scheduling jitter. Native translation unit
not compiled locally (development headers unavailable).

    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 tests/voice_m91_reserve_jitter_selftest.c -o .audit/m9-native/jitter-r0
    .audit/m9-native/jitter-r0
    cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=256 tests/voice_m91_reserve_jitter_selftest.c -o .audit/m9-native/jitter-r256
    .audit/m9-native/jitter-r256
    cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=256 tools/voice_m91_pw_e_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-e-bridge-r256

Repeat r2 protocol: bridge 30 s, consumer 60 s sample target,
45 s timeout and latency=512; fresh explicit serials and no
fallback. Native and supervisor must complete successfully, check
exact_pcm and actual quantum, publication ages and terminal counts.
Inspect last_render_* on failure. Consumer may exit nonzero after
normal native removal. If stable, repeat under longer load before
acceptance. If not, prioritize coordinate-safe dry deadline fallback
rather than endlessly increasing the reserve. Full 50 ms target
and Super+C still pending. No audio or event details committed.
