# Exact arithmetic contracts — Lean 4.5.0

Status: **proof source candidate, kernel execution pending**. The toolchain
is pinned to leanprover/lean4:v4.5.0. No mathlib or external theorem packages
required. No user-defined axiom or admitted proof is included. The assistant
environment did not contain Lean and could not download it. Do not mark
theorems checked before actual execution and axiom review.

~~~bash
cd formal
lean --version
lean AudioContracts.lean
~~~

Use an already installed 4.5.0 toolchain. Installing it is an explicit
operator action, never performed by CueWire.

## Refinement map

| Model | Actual source | Scope |
| --- | --- | --- |
| correctionMagnitude / blend | tools/voice_m92_active.h | Endpoint non-overshoot in biased PCM16 and product magnitude |
| gainStep | tools/voice_m92_active.h | <=128, <=previous+1, <=wet remainder, zero at final wet coordinate |
| selectSample / two_stage | tools/voice_m87_base_mix.py, tools/voice_m89_sparse.py | Disabled/invalid candidate bypass and range, after rounding |
| publish / Counts | tools/voice_m92_active.h, tools/voice_m91_deadline.h | Single-coordinate dry fallback and one-step count conservation |

C expression x+trunc((w-x)*g/128) maps to biased coordinates X=x+32768,
W=w+32768. If W>=X, add floor((W-X)*g/128); otherwise subtract
floor((X-W)*g/128). This models truncation towards zero of the signed
correction, not direct signed Euclidean division. For g<=128, correction
magnitude <= endpoint distance. Unbounded arithmetic plus intermediate
product bound does not certify actual C casts or memory safety.

NumPy rint, finite checks, signed representation, spectral estimation,
mask calculation and floating point are abstracted. Selection theorems
require correct candidate computation/validation. The model is not an
extraction or proof of IEEE-754 behavior, FFT result, acoustic fidelity,
deadline performance, or entire ring/packet code. A green kernel run
proves only the stated contracts.

## Next obligations

1. Kernel check pinned 4.5.0 and archive axiom output.
2. Signed C/PCM byte encoding and machine integer refinement; independent
   oracle cross-check of actual C at endpoints, all gains and directions.
3. Inductive bounded raw/wet rings, wrap, late discard, no duplicate
   coordinate, gap and fault behavior.
4. Exact rational mask support and frame smoothing/weight bounds.
5. Idealized mixer independence/sample ceiling, then explicit FP and
   FFT/median semantics with source refinement.
6. Independent physical speech-quality, deadline and lifecycle evidence.

No epsilon-based equality claims; do not confuse exact sample identity
with proof of voice quality.


An independent exact finite C check now exists at
[tests/voice_m92_arithmetic_oracle.c](../tests/voice_m92_arithmetic_oracle.c).
See [executed evidence](../docs/research/native-arithmetic-evidence.md).
This strengthens the model-to-implementation link for the tested arithmetic
domain; it is still not a Lean kernel check or full C refinement.
