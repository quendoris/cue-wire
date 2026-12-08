# Native arithmetic oracle — independent finite check

Date 2026-12-08. Scope: accepted M9.6e native header path, not a physical
audio test or Lean kernel proof. Source was retrieved at the accepted
commit and reconstructed locally; each of the four exact Git blob hashes
was independently recomputed with git hash-object before compiling.
The oracle source was created and run in the assistant container.

## Inputs and hashes

| File | Git blob SHA-1 | SHA-256 |
| --- | --- | --- |
| tools/voice_m91_bridge_ring.h | 0b97e0c5c2609a6d64a3699ddc39dab99e2de604 | 3f21c62d27b4ea4fa4ac525dfdaecd5c78e50232d1a347d1e0678737cd88806d |
| tools/voice_m91_deadline.h | ea1aa611d5eba1525b9a6f8a0011cedc4196a478 | 131d7c295b23594d20747a187973fa3052e43dce0f1f3d080ab1eb5ee7c9c9b2 |
| tools/voice_m92_startup.h | ae161b0dae9a3d362329030178c0cc83e1ca33d4 | 1f1df6fe18077985d01b0abf38a0ec8bb1678d3007b9f13f51b3dc7c442ca216 |
| tools/voice_m92_active.h | 05256472b44a2859c2b8b296f57654ae9cc5ebbc | 5a67e055a5379bb6827dfb30b8f7f16a4fc03e39f27df597ea66f4eab557c1a1 |
| tests/voice_m92_arithmetic_oracle.c | e0f01d952b5cdff7ead2c8a000db8d85cd65ab25 | c3cb4c0337c4df91b13b169297175b9b069b0bed7a7ae04629161fb0df5721ff |

## Method

For each difference d in [-65535,65535] and each g in [0,128],
choose two endpoint translations of the same difference in PCM16.
Place bytes at one of two ring coordinates 8191 and 8192. Construct
a valid started single-sample render state with wet remainder g and
prior gain g-1 (zero if g=0). Execute the actual active_render header.
Independently compute the biased nonnegative magnitude correction
(d_abs*g)>>7, then restore direction and encode PCM16 bytes. Check
exact output, endpoint interval, selected gain and cursor advance.
This exhausts differences and gains at the two extremal translations,
not every possible (x,w) pair or complete reachable streaming history.
Then evaluate all dry PCM16 values and reject missing wet with nonzero
gain. No FFT, floats, epsilon or audio devices.

## Executed result

Compiler: cc (Debian 14.2.0-19) 14.2.0. Both commands succeeded:

~~~bash
cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 tests/voice_m92_arithmetic_oracle.c -o /tmp/cuewire-arithmetic
/tmp/cuewire-arithmetic
cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all -DBRIDGE_RESERVE=0 tests/voice_m92_arithmetic_oracle.c -o /tmp/cuewire-arithmetic-ubsan
/tmp/cuewire-arithmetic-ubsan
~~~

Both printed:

~~~text
active_render arithmetic: 33816318 wet cases, 65536 exact dry PCM16 values, 128 invalid missing-wet gains rejected
~~~

No UBSan report. These are two executions of the same finite domain,
not 67 million distinct cases. The test does not establish acoustic
quality, general ring safety, cross-platform semantics, live delivery,
or kernel verification of formal/AudioContracts.lean. All remain
separate gates.
