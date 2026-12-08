# F02.3 — composition and bounded proof scope

Status: F02.3a operator-accepted, 18/18 empty dependency sets.
Accepted F01/F02/ring (92 declarations) sources are unchanged.

The Machine contains actual logical cursor state from F02.1, two physical
slot maps from F02.2 and previous fade gain. Source functions are fixed
biased PCM values supplied by capture and the worker. Good combines
coordinate validity, pointwise memory consistency, gain <=128 and
positive gain implying sufficient remaining wet data.

Action mirrors successful capture, offset-checked return, wet/dry
publication and silent startup. Wet publication reads both physical rings
at rawOut as active_read does, records wetOut separately, and computes
F01 blend with gainStep(previous, wetIn-(rawOut+1)). Dry publishes raw,
with the actual zero-gain guard. no_wet_gain_zero derives that guard
from Good when wet is absent. No function extensionality is used.
The ideal output uses the original coordinate source functions rather
than physical memory. Correct proves exact equality and alignment.
History proves preservation and correctness over every finite successful
history, and projects to the existing Run to reuse contiguity and
uniqueness. PCM range and zero-gain identity are separate explicit
corollaries under bounded source values.

## Stopping rule

Do not pursue a complete reimplementation of Lean's library, formal
verification of PipeWire or arbitrary external software. Accept the
formal corpus when the four modules pass the strict gate and its
assumptions/limitations have been checked against the used native code.
Use the existing exact native arithmetic oracle, native bridge tests,
DSP regression suites and complete local audit for implementation evidence.
If a specific unresolved mismatch affects the implemented contract,
fix or document it before closure; do not add unrelated theorem families.

The model is about successful prefixes, not whole-machine safety:
C byte encoding, overflow guards, actual array/packet semantics, startup
budgets, block fault effects, concurrent scheduling and OS delivery are
not formally refined. The source functions assume truthful ordered input;
FFT, float rounding and acoustic classification remain implementation and
empirical obligations, not mathematically verified by these modules.
No claim of a fully verified sound processor. In particular the
spectral F and mixer float path are outside the formal range proof.
A later compact mask/mixer contract is only warranted if tied to the
actual used formulas and not confused with IEEE-754 or audio quality.

## F02.3 first operator run and F02.3a repair

At `c5d764557ca48958dfe108ac7cdc30228c4590da`, the operator screenshot shows the ring gate at 23/23 and
12/18 empty dependency sets in the final module. The previous strict
modules precede the final module and remain unchanged. Two rewrite failures
were reported: consumeDry_good (projection of consumeDry not reduced)
and correct_zero_gain (match on some not reduced). Four downstream
proofs depend on the first failed declaration through action_good.
Six final declarations report sorryAx; no other axiom dependencies were
reported. These are elaboration errors, not counterexamples.
F02.3a explicitly changes the hypothesis/goal to its definitionally equal
form and uses equality transport with the accepted blend_zero theorem.
No definitions, hypotheses, theorem statements, audit gates or runtime
sources changed. At the time of repair the new kernel run was pending; F02.3a subsequently passed. Evidence is operator-supplied,
not an independent execution.

## Closure

The operator's subsequent strict run at `04cffa6f0d861a3ad54639ef27899cc4bd810f8c` displays the ring
23/23 and final 18/18 summaries and no visible error or warning. The
script runs the earlier modules first and stops on failure. The four
modules (110 declarations in total) are accepted at their existing scope.
See [formal closure](formal-closure.md) for frozen blob IDs, screenshot
SHA-256 and the remaining implementation audit. No new proof family added.
