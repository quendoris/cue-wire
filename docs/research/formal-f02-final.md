# F02.3 — composition and bounded proof scope

Status: 18 new theorem candidates, operator Lean 4.36.0 run pending.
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
