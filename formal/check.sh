#!/usr/bin/env bash
# Explicit, strict formal gate. No installation or audio runtime.
set -euo pipefail
cd "$(dirname "$0")"
lean_bin="${LEAN_BIN:-${ELAN_HOME:-$HOME/.elan}/toolchains/leanprover--lean4---v4.36.0/bin/lean}"
[[ "$lean_bin" = /* && -x "$lean_bin" ]] || { echo "Set LEAN_BIN to the absolute installed Lean 4.36.0 executable" >&2; exit 2; }
version="$("$lean_bin" --version)"
printf '%s\n' "$version"
grep -Eq 'version 4\.36\.0([ ,]|$)' <<< "$version"
# Preserve complete output before checking it. No masking of exit status.
log="$(mktemp)"
trap 'rm -f -- "$log"' EXIT
"$lean_bin" -DwarningAsError=true AudioContracts.lean 2>&1 | tee "$log"
expected="$(grep -c '^#print axioms ' AudioContracts.lean)"
actual="$(grep -c "^'CueWire\." "$log" || true)"
empty="$(grep -c "^'CueWire\..*does not depend on any axioms" "$log" || true)"
printf 'Axiom audit: %s/%s empty dependency sets (%s reported)\n' "$empty" "$expected" "$actual"
[[ "$actual" == "$expected" && "$empty" == "$expected" ]]
if grep -Ei 'warning:|error:|sorryAx' "$log"; then exit 1; fi
