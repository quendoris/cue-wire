# F02.1 — absolute coordinate contracts

Status: **F02.1a operator-accepted, 39/39 empty dependency sets.**
F01.2 remains unchanged and independently checked. Model maps to
accepted M9.6e source at 7f01096f86880304651712eede41e1f3b5add580:
[ring](../../tools/voice_m91_bridge_ring.h),
[return/trim](../../tools/voice_m91_deadline.h),
[active render](../../tools/voice_m92_active.h),
[packet parser and send](../../tools/voice_m91_pw_deadline_bridge.c).

## State and transitions

Raw input R, published P, wet input W, wet read Q. All counters are Nat.
Valid state requires:

    P <= R; W <= R; Q = min(P,W)
    R <= P+8192; R <= W+8192; R <= UINT64_MAX
    P = wetCount + dryCount
    Q = wetCount + discarded

The wet occupancy bound W <= Q+8192 follows, as does the pre-trim
space for a nonfuture returned packet. Sum inequalities avoid
accidentally accepting a reversed cursor via truncated subtraction.

| Operation | Guard / state change |
| --- | --- |
| Capture n | Positive, both raw capacity and unreturned lag fit, no raw input overflow; R += n. |
| Return n | Packet offset equals W, 1..512, not future, fits wet ring before trim. W += n; Q = min(P,W); discarded += newQ-oldQ. |
| Wet publication | P < W; emit raw coordinate P and wet coordinate Q; P++, Q++, wetCount++. |
| Dry publication | W <= P < R; emit P without wet; P++, dryCount++. |
| Startup | Stutter on PCM coordinates; no publication in this trace. |

Return guards correspond to successful packet acceptance, not arbitrary
untrusted bytes. C send also validates timestamp, source and layout;
successful capture abstracts the complete packet writes. Startup here is
an overapproximation (unrestricted silent stutter), not a proof of the
128-call/8192-frame startup budgets. Render is the per-sample part of
active_render, not the older dry whole-block policy. We do not yet model
the gain state/fault guard or block atomicity. A fault ends the successful
prefix; no claim about C side effects during a failing operation.

## Proof obligations

The candidate includes a preservation proof for each operation and then
induction on any finite Run, not just selected sample counts. Validity
is a property proved after transitions, not a premise about successors.
Trace proof derives exact publication coordinates start+i, length equals
cursor advance, and equality of two published coordinates implies the
same trace index. Wet publication records two distinct state fields
(P and Q) before proving equality. Return after the deadline trims to
min(P,W), with exact discard delta. Both ring occupancies and the
unreturned lag are bounded for every reachable valid state. A separate
induction proves monotonicity of all four absolute cursors. The index
uniqueness proof uses direct constructive addition cancellation rather
than the upstream simp proof.

Theorem names and every printed transitive axiom set are checked by
formal/check.sh with warnings treated as errors. See the subsequent operator acceptance record below.

## Deliberate boundary

Absolute cursor arithmetic is not a proof of physical slot refinement.
Next F02.2: prove modulo-8192 injectivity on a live half-open interval;
represent stored sample payloads, wrap and overwrite, and compare actual
C operations against an independent coordinate oracle. Further obligations:
startup limits, uint64 intermediate expressions, gain/availability
compatibility, byte packet framing and fault termination. No scheduler,
audio quality, or physical delivery guarantee follows from F02.1.

## F02.1 operator run and F02.1a repair

On Lean 4.36.0 at `7051ce843e7fc0c5356464d5d02a62920d8901ca` the operator's pasted strict-check output
confirmed F01 30/30 empty dependency sets. For F02, 30/39 printed sets
were empty; 9 contained only sorryAx, with no propext, Quot.sound or
Classical.choice reported. The five directly failing proofs were
step_preserves, step_raw_ready, step_aligned, step_wet_available and
step_advances. The four downstream failures were run_preserves,
run_advances, run_aligned and run_from_empty. Lean reported too many
constructor alternative variables because the source state index is
already determined in cases on Step. This is an elaboration failure,
not an established counterexample to the mathematical statements.
The repair removes the redundant pattern names, infers the state from
its validity proof, and retains all definitions, guards, 39 theorem
statements and strict gate unchanged. Recheck on the operator toolchain
is pending. This evidence is from the supplied text log, not a new
independent kernel execution.

## F02.1a acceptance — 2026-12-08

Operator screenshot following the repair at `cd7e917edda6c7f2960d97a91206eff9e9c3e4b8` displays
F01 30/30 and F02 39/39 empty dependency sets, returned shell prompt,
no visible warnings/errors. Compiler pinned to 4.36.0 in the gate.
F02 source Git blob ae79d99923f3d6f59391ab6d66d3c6a239b2f551;
strict check blob 859cfbe622cf41424b648304078dd8a83a2a2efb.
Supplied screenshot SHA-256:
`fbe342946d62f89171a28fc0b06f409f737f208aa3370b1d1457011f8a5dabe6`.
Screenshot not committed. This is operator evidence, not independent
assistant kernel execution. F01/F02 accepted Lean sources unchanged.
Next: [F02.2](formal-f02-ring.md).
