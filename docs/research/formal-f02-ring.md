# F02.2 — ring memory and modulo address contracts

Status: operator-accepted, 23/23 empty dependency sets.
F01.2 (30) and F02.1a (39) remain frozen.

## Address arithmetic

Native bridge uses BRIDGE_CAP=8192 samples and bytes[2*BRIDGE_CAP].
For absolute coordinate a, slot=a % k, byte pair=(2*slot,2*slot+1).
We derive quotient witnesses by induction on Lean's actual Nat.modCore.go,
not by postulating the usual division identity or using upstream
Nat.div_add_mod/mod_eq_ite. The proof is generic in positive k. Two equal
remainders with distinct quotient witnesses imply separation by at least k.
Consequently modulo is injective on any live half-open interval [lo,lo+k).
The two byte intervals for distinct live samples are disjoint, and each
address is below 2*k. F02.1 bounds instantiate this for raw and wet.

## Pointwise memory model

Memory is a function of physical slot to arbitrary payload, not absolute
coordinate. Logical source is a separate function held fixed throughout
the proof. Consistency requires that all live coordinates read the
corresponding source payload. Freed slots are unconstrained, not zeroed.

store updates exactly one slot. append_preserves proves all old live
samples survive, and the appended sample reads back correctly, even at
wrap, provided the enlarged live interval fits. fill models the ordered
per-sample writes of a complete block; induction proves the contract for
any block length fitting the ring. discard only restricts live coordinates.
capture_memory and return_memory link these facts to F02.1, including the
wet buffer capacity BEFORE trimming and exact late prefix removal.
raw_read_exact and wet_read_exact prove the read at the publication
coordinate, under the memory relation.

Source: tools/voice_m91_bridge_ring.h bridge_push/bridge_render;
tools/voice_m91_deadline.h deadline_return/deadline_trim;
tools/voice_m92_active.h active_read/active_render.

## Limits and next work

A payload can represent a pair of bytes, but this is not yet a proof of
C little-endian encode/decode, source offset arithmetic, machine overflow,
or actual array semantics. Fixed logical source represents truthful
capture/returned payloads; no proof the worker computes correct audio.
No full inductive combined memory/trace theorem or fault/startup refinement
in this revision. These are the next layer, with an independent native
coordinate oracle. No new C execution claimed. All proofs must pass
the pinned Lean 4.36.0 gate with empty transitive axiom sets.

## F02.2 operator acceptance — 2026-12-08

Screenshot from the operator after the revision at `7c3c9fc2808651eb20b31a2cc484d1ad897b1d95` shows
F02 39/39 and F02-ring 23/23, returning to the shell with no visible
errors/warnings. The strict script checks F01 first; its 30/30 result was
previously accepted, and its successful completion is implied by reaching
the final module. Screenshot does not show the F01 output itself.
RingContracts.lean blob 62022880bc182c4d4b1f4cb23887f0bfa51bb7b9.
check.sh blob a69e64a414a6d9ce5a8aa1a122d096e0a578d259.
Screenshot SHA-256 d94e54507df77a108ec8210610994a1bcf51ff32ad90745a60a34dfdc9b57c83.
Image not committed. No independent kernel run claimed. All 92 existing
proof statements and sources frozen. Next: [composition](formal-f02-final.md).
