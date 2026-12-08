# F01.2 — constructive arithmetic acceptance

Date: 2026-12-08. Evidence: operator screenshot of the strict check and
standard-library probes, supplied in conversation. This is a recorded
operator execution, not an independent assistant Lean run.

- Source commit: `59870562c77fe0da456820802a499091a56acad6` (the observed run follows the pull of F01.2).
- AudioContracts.lean Git blob: `c0069b0b843916b79b7ddbfbf547c7189d751d2e`.
- check.sh Git blob: `caf2d46cc7d825ee89e47a2d86e98152593debf8`.
- Compiler: Lean 4.36.0, x86_64-unknown-linux-gnu, Release,
  commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9`.
- SHA-256 of supplied screenshot bytes:
  `38043941c3a7a676a39c45498b18fec191de19de2b8d605c716a509bae8dfe03`.
  Screenshot retained outside the repository; digest identifies the
  supplied evidence, not a signed machine-readable test log.

## Progression

| Revision | Empty sets | propext | Quot.sound | Classical.choice | sorryAx |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial baseline (9 probes of 21 theorems) | 2/9 | 7 | 2 | 0 | 0 |
| F01.1 | 21/27 | 3 | 0 | 0 | 6 |
| F01.2 | 30/30 | 0 | 0 | 0 | 0 |

Columns count declarations depending on each axiom, not disjoint groups.
F01.1 had one elaboration error and its propagated sorryAx dependencies.
F01.2 displayed:

~~~text
Axiom audit: 30/30 empty dependency sets (30 reported)
~~~

The strict check enables warningAsError, checks compiler version and
requires every printed project dependency set to be empty. The displayed
run contains no error or warning. The source of the 30 theorems and gate
has not been changed for this evidence commit.

## Library control, not a failure

LibraryAxioms.lean intentionally prints original upstream theorem
dependencies. Four of its 18 probes retain propext:
Nat.div_add_mod, Nat.div_eq_ite, Nat.sub_add_cancel, Nat.add_sub_cancel.
The other 14 displayed sets are empty. Keep this negative control.
The two cancellation identities have constructive equivalents in
CueWire; the two division lemmas were bypassed by direct fuel induction
on the actual Nat.div.go, with the original bound preserved.
No need to patch upstream, or reproduce unused stronger theorems as a
condition of acceptance. This says nothing about the axiom sets of all
other Lean library declarations.

## Reproduce and capture local logs

Use an already installed Lean 4.36.0. From the repo root:

~~~bash
(
  set -euo pipefail
  umask 077
  mkdir -p .audit
  out="$(mktemp -d "$PWD/.audit/formal-f01-XXXXXXXX")"
  git rev-parse HEAD > "$out/commit.txt"
  git status --porcelain=v1 > "$out/worktree.txt"
  sha256sum formal/AudioContracts.lean formal/check.sh formal/LibraryAxioms.lean > "$out/source-SHA256SUMS"
  (
    cd formal
    lean --version
    lean LibraryAxioms.lean
  ) 2>&1 | tee "$out/library.log"
  LEAN_BIN="$(command -v lean)" bash formal/check.sh 2>&1 | tee "$out/check.log"
  (cd "$out" && sha256sum commit.txt worktree.txt source-SHA256SUMS library.log check.log > SHA256SUMS)
  printf 'Evidence: %s\n' "$out"
)
~~~

The output is local, no upload. This is a reproduction command, not a
claim that the machine-readable log has already been collected.

## Boundary and next stage

F01.2 proves the stated Nat arithmetic/selection/publication model.
It does not prove all of C, Python, Rust, FFT or acoustic quality.
The independent C arithmetic oracle is complementary finite evidence,
not a full refinement theorem. F02 must establish a stateful model of
raw input, publication and returned wet cursors; late prefix discard,
monotone coordinates, capacity and fault paths are new obligations.
Do not change F01.2's accepted proof merely to remove upstream diagnostic
output.
