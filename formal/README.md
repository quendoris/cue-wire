# Exact arithmetic contracts — Lean 4.36.0

Status: **F01.2 operator-accepted: 30/30 declarations, empty transitive axiom sets, no warnings or errors.**
See [F01.2 evidence](../docs/research/formal-f01-evidence.md).
The 2026-12-08 baseline compiled all 21 theorems with four warnings.
Nine printed dependency sets: two empty, five propext, two propext and
Quot.sound. No sorryAx or Classical.choice in those nine.
The revision retains the same public model, removes simplifier-based
conditional proofs and replaces the division lemma with direct fuel
induction on Nat.div.go. All theorem dependencies are now printed.
No mathlib, no new axioms. Pin 4.36.0 to match the observed compiler.
The F01.2 result is specific to the frozen source and compiler below, not a proof of all runtime code.

~~~bash
cd formal
lean --version
lean AudioContracts.lean
~~~

Use an already installed 4.36.0 toolchain. Installing it is an explicit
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

1. F01.2 operator kernel check completed on 4.36.0; preserve the strict gate for all later revisions.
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

## F01.1 operator run and F01.2 revision

At fd2ae95, the operator's Lean 4.36.0 run reported 21/27 empty
dependency sets. Quot.sound and Classical.choice were absent from all
printed sets. One elaboration error (maximum recursion depth, line 99)
introduced sorryAx into the division-bound chain (six affected theorems);
three of these also depended on propext via Nat.sub_add_cancel and
Nat.add_sub_cancel. LibraryAxioms.lean independently identified both
cancellation dependencies and confirmed Nat.div.go and its fuel lemma
have empty axiom sets. The strict gate correctly failed.

F01.2 introduces two structural cancellation proofs and a general positive
divisor bound, specialized to the original 128 afterward. The original
statements and definitions are preserved, no recursion limit is raised,
and all 30 declarations are included in the dependency gate. At the time of that revision this was pending. The subsequent operator run
accepted all 30; see the linked evidence record.

## F02.1 — stream coordinates

[StreamContracts.lean](StreamContracts.lean) extends the accepted F01.2 with
an inductive successful-prefix model. See [F02 scope and source mapping](../docs/research/formal-f02.md).
Run both modules via `LEAN_BIN="$(command -v lean)" bash check.sh` from formal.
Compiler artifacts are confined to a temporary directory. F02.1a was accepted on the operator toolchain: 39/39 empty sets,
F01 remains 30/30. See the evidence in the F02 document.

## F02.2 — physical slot arithmetic

[RingContracts.lean](RingContracts.lean) adds 23 proof candidates:
constructive modulo decomposition, slot and byte interval uniqueness,
pointwise sample storage, batch append and discard preservation, and
read correctness connected to F02.1. See [ring scope](../docs/research/formal-f02-ring.md).
All 23 accepted on the operator toolchain, with empty axiom sets.

## F02.3 — bounded final composition

[FinalContracts.lean](FinalContracts.lean) contains 18 candidates linking
ring payloads, coordinates, wet availability, taper gain and output PCM.
See [scope and stopping criteria](../docs/research/formal-f02-final.md).
All four modules use the strict gate. New module pending kernel verification.
