#!/usr/bin/env bash
# Explicit, strict formal gate. No installation or audio runtime.
set -euo pipefail
cd "$(dirname "$0")"
lean_bin="${LEAN_BIN:-${ELAN_HOME:-$HOME/.elan}/toolchains/leanprover--lean4---v4.36.0/bin/lean}"
[[ "$lean_bin" = /* && -x "$lean_bin" ]] || { echo "Set LEAN_BIN to the absolute installed Lean 4.36.0 executable" >&2; exit 2; }
version="$("$lean_bin" --version)"
printf '%s\n' "$version"
grep -Eq 'version 4\.36\.0([ ,]|$)' <<< "$version"
# Isolated compiler outputs. Keep the accepted F01 source untouched.
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
check_module() {
  local file="$1" ns="$2" label="$3"; shift 3
  local log="$tmp/$label.log" expected actual empty
  "$@" 2>&1 | tee "$log"
  expected="$(grep -c '^theorem ' "$file")"
  # Require a unique audit of every explicit theorem, not just a total.
  sed -n 's/^theorem \([^ (:{]*\).*/\1/p' "$file" | LC_ALL=C sort > "$tmp/decls"
  sed -n 's/^#print axioms \([^ ]*\)$/\1/p' "$file" | LC_ALL=C sort > "$tmp/probes"
  diff -u "$tmp/decls" "$tmp/probes"
  sed -n "s/^'${ns}\.\([^']*\)' does not depend on any axioms$/\1/p" "$log" | LC_ALL=C sort > "$tmp/empty"
  diff -u "$tmp/decls" "$tmp/empty"
  actual="$(grep -c "^'${ns}\." "$log" || true)"
  empty="$(wc -l < "$tmp/empty")"
  printf '%s axiom audit: %s/%s empty dependency sets (%s reported)\n' "$label" "$empty" "$expected" "$actual"
  [[ "$actual" == "$expected" && "$empty" == "$expected" ]]
  if grep -Ei 'warning:|error:|sorryAx' "$log"; then exit 1; fi
}
check_module AudioContracts.lean CueWire F01 \
  "$lean_bin" -DwarningAsError=true -o "$tmp/AudioContracts.olean" AudioContracts.lean
check_module StreamContracts.lean CueWire.F02 F02 \
  env LEAN_PATH="$tmp" "$lean_bin" -DwarningAsError=true -o "$tmp/StreamContracts.olean" StreamContracts.lean
check_module RingContracts.lean CueWire.F02.Ring F02-ring \
  env LEAN_PATH="$tmp" "$lean_bin" -DwarningAsError=true -o "$tmp/RingContracts.olean" RingContracts.lean
check_module FinalContracts.lean CueWire.F02.Final F02-final \
  env LEAN_PATH="$tmp" "$lean_bin" -DwarningAsError=true FinalContracts.lean
