# M9.1f — coordinate-safe dry deadline bridge

## M9.1e-r3 physical checkpoint
Operator supplied aggregate screenshot: reserve 256, native ok=false,
fault="source ring starvation", consumer exit 1, bytes 1445888.
Input 722432, returned 719616, published 719360, tail 3072.
Input/output successful block sizes 512 throughout. Startup silence
3072 frames, first ready 768, min successful ready 768 and remaining
256, peak 1024. Failing request 512, ready 256, inflight 2816,
pending parser bytes zero, already started true. Publication age
52734547..53767191 ns over 719360 frames. No graph clock, flagged
input or no-buffer faults. This establishes post-start shortage
with fixed quantum, not necessarily computation overload. The
256 reserve did not resolve starvation. Do not accept it as stable.

## New separate client
Keep existing Python supervisor and E dry mode. Build separate
native deadline client with zero startup reserve; original strict
bridge unchanged. A second 8192-frame PCM ring retains original
bytes until publication. Its out cursor is the publication coordinate.
The existing returned E ring has independent contiguous receive
cursor. Startup uses existing E readiness threshold and at most
eight explicitly EMPTY startup requests. After startup, each
request chooses a whole E block only if its entire absolute range
is ready, and compares it byte-for-byte against the retained original
before publication. Otherwise publish the original block at exactly
that coordinate. Trim returned prefixes already published directly,
including late returns received after the output cursor advanced.
No duplicate frames, post-start silence, cursor skips, resampling,
waiting or restarting. No keyboard access or active correction.
Count E published frames, dry bypass frames/blocks, discarded return
frames, raw/returned ring occupancy and native PCM mismatch.
Successful session requires input = output + terminal raw tail;
output = E published + dry bypass; returned = E published +
discarded return + remaining returned ring. The returned cursor may
lag the publication cursor; old output<=returned rule no longer
applies. Python verifies every received input including EOF flush,
not necessarily delivered to consumer. Native publication age
still measures capture callback to queueing, not full ADC delay.
PipeWire delivery itself is not independently byte-verified.

Original and returned ring each bounded to 8192 frames; outstanding
sent/unreturned and sent/unpublished bounded separately. Two
existing nonblocking pipes unchanged. Raw starvation, corrupt
packets, E/raw mismatch on selected E blocks, full pipe, clock
fault or worker exit still fatal. This is a deadline miss policy,
not arbitrary worker-failure recovery. Raw/wet transition is
byte-identical only in dry validation; active correction needs
separate transition and deadline policy tests. No system changes,
background service or autostart. Super+C still unverified.

## Verification
Local exact header blob ea1aa611d5eba1525b9a6f8a0011cedc4196a478,
existing ring blob 0b97e0c5c2609a6d64a3699ddc39dab99e2de604.
Selftest compiled with -Wall -Wextra -Werror and separately with
AddressSanitizer and UndefinedBehaviorSanitizer; both passed.
1536512 exact output frames, 1000 dry substitutions of 512 frames,
subsequent E return and late prefix discard, 1024-frame renders,
ring wrapping, raw starvation and mismatch rejection. Constructed
schedule, not a PipeWire or actual E benchmark. Native translation
unit not compiled locally: no PipeWire development headers.
Native integration must be tested on Arch.

    cd /data/cue-wire
    git pull --ff-only
    cc -x c -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 -DCUEWIRE_DEADLINE_SELFTEST tools/voice_m91_deadline.h -o .audit/m9-native/deadline-selftest
    .audit/m9-native/deadline-selftest
    cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=0 tools/voice_m91_pw_deadline_bridge.c $(pkg-config --cflags --libs libpipewire-0.3) -o .audit/m9-native/pw-deadline-bridge

Run existing voice_m91_e_bridge.py with --bridge pointing to the new
binary, current physical serial, --seconds 30. Same r2 consumer
protocol with fresh Node serial, --latency=512, --sample-count=2880000
and timeout 45s. Consumer may exit nonzero when source removed.
Require both reports ok=true, exact_pcm=true, native_pcm_mismatch
false, raw_deadline_fault false and count conservation. Observe
bypass ratio and age; repeat longer if successful. If no bypass
occurs, physical success does not exercise miss recovery; later
controlled worker-delay injection may be useful. No full 50 ms
claim. Check default source and node removal separately.


## Physical deadline checkpoint and operator decision

Operator supplied screenshot of the 30 s run at requested 512-frame
consumer latency and zero reserve. Supervisor ok=true, exact_pcm=true,
1430016 input/output samples, 2793 input packets, 5586 E output
blocks, wall 30019329082 ns. Python returned 1427968 frames to pipe,
2048 verified but not returned. Native publication 1427456 frames =
1426944 E frames + 512 original bypass frames. One bypass block;
512 late returned frames discarded, 512 returned frames remain.
Raw tail 2560 = 1430016 - 1427456. Native PCM mismatch and raw
deadline fault both false; no flagged input, clock or no-buffer faults.
Publication age min 52638419 ns, max 53894234 ns. Consumer received
2861056 bytes and exit 1 after source removal, consistent with the
intentional longer consumer protocol. Native report beginning not
visible; supervisor success requires native exit zero. No independent
consumer byte identity or physical end-to-end delay measurement.
This exercises a genuine deadline miss with exact dry output.
Bypass share 512/1427456 (approximately 0.0359 percent).

Operator explicitly prioritizes reliable sound and natural voice over
the 50 ms target; return to observed 1024-frame graph operation,
zero startup reserve, and approximately 64 ms internal residence
(62.342591..65.900269 ms in accepted strict M9.1e run). This is
a measured baseline, not a hard full-path latency guarantee.
Do not force global quantum, tune to a particular keyboard, shrink
analysis windows, or add reserves just to chase a latency number.
Preserve strict pw-e-bridge-r0 as the proven dry baseline. Preserve
deadline bridge as a separate candidate for defensive continuity
at requested consumer latency 1024; its live operation at that
quantum has not yet been validated. One finite confirmation at
1024 with consumer remaining attached until native timer, then
proceed to explicit active processing and Super+C lifecycle tests.
No active correction authorized yet; exact-dry substitution does
not establish click-free active wet/dry switching. No code change,
no automatic restart, persistent settings, or default-device changes.
