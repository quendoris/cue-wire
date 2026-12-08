#!/usr/bin/env bash
# Explicit foreground local audit; never install or open audio devices.
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
if [[ $# != 1 ]]; then echo "Usage: bash tools/audit_m96e.sh /absolute/voice-lab/bin/python" >&2; exit 2; fi
voice="$1"
[[ "$voice" = /* && -x "$voice" ]] || { echo "Provide existing absolute voice-lab interpreter" >&2; exit 2; }
git diff --quiet && git diff --cached --quiet || { echo "Tracked working tree must be clean" >&2; exit 2; }
[[ ! -L .audit ]] || { echo "Refuse symlink .audit" >&2; exit 2; }
mkdir -p .audit
out="$(mktemp -d "$PWD/.audit/research-m96e-XXXXXXXX")"
finish() {
  status=$?
  trap - EXIT
  printf '%s\n' "$status" > "$out/exit-status.txt"
  (cd "$out" && find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 -r sha256sum -- > SHA256SUMS)
  printf '\nAudit exit=%s; evidence: %s\n' "$status" "$out"
  exit "$status"
}
trap finish EXIT
run() {
  local label="$1"; shift
  printf '\n--- %s ---\n' "$label"
  "$@" 2>&1 | tee "$out/$label.log"
}
git rev-parse HEAD > "$out/commit.txt"
git status --porcelain=v1 > "$out/worktree.txt"
git ls-files -z | xargs -0 -r sha256sum -- > "$out/tracked-SHA256SUMS"
git verify-commit HEAD > "$out/commit-signature.log" 2>&1 && echo VERIFIED > "$out/commit-signature-status.txt" || echo NOT_VERIFIED > "$out/commit-signature-status.txt"
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1
export CARGO_TARGET_DIR="$out/cargo-target"
run rust-version rustc --version
run cargo-version cargo --version
run python-version python3 --version
run voice-dependencies "$voice" -c 'import sys,numpy,scipy; print(sys.version); print("numpy",numpy.__version__,"scipy",scipy.__version__)'
run ffmpeg-version ffmpeg -version
run cc-version cc --version
run pipewire-version pkg-config --modversion libpipewire-0.3
run rust-tests cargo test --locked --offline --all-targets
run python-operator python3 -m unittest discover -s tests -p 'test_cuewire_*.py' -v
run voice-m8 "$voice" -m unittest discover -s tests -p 'test_voice_m8[56789]_*.py' -v
run voice-m9 "$voice" -m unittest discover -s tests -p 'test_voice_m9[12]_*.py' -v
run rust-release cargo build --release --locked --offline
run native-selftest-build cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 tests/voice_m92_active_selftest.c -o "$out/active-selftest"
run native-selftest "$out/active-selftest"
run arithmetic-oracle-build cc -std=gnu11 -O2 -Wall -Wextra -Werror -DBRIDGE_RESERVE=0 tests/voice_m92_arithmetic_oracle.c -o "$out/arithmetic-oracle"
run arithmetic-oracle "$out/arithmetic-oracle"
run arithmetic-ubsan-build cc -std=gnu11 -O1 -g -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all -DBRIDGE_RESERVE=0 tests/voice_m92_arithmetic_oracle.c -o "$out/arithmetic-ubsan"
run arithmetic-ubsan "$out/arithmetic-ubsan"
# pkg-config flags intentionally split.
flags=($(pkg-config --cflags --libs libpipewire-0.3))
run native-bridge-build cc -std=gnu11 -O2 -Wall -Wextra -DBRIDGE_RESERVE=0 tools/voice_m91_pw_deadline_bridge.c "${flags[@]}" -o "$out/native-bridge"
sha256sum "$out/cargo-target/release/cuewire" "$out/native-bridge" > "$out/binaries-SHA256SUMS"
(
  cd formal
  # Direct preinstalled compiler, never invoke an elan download shim.
  lean_bin="${LEAN45:-${ELAN_HOME:-$HOME/.elan}/toolchains/leanprover--lean4---v4.5.0/bin/lean}"
  [[ "$lean_bin" = /* && -x "$lean_bin" ]] || { echo "Set LEAN45 to the existing absolute Lean 4.5.0 compiler binary"; exit 2; }
  run lean-version "$lean_bin" --version
  grep -Eq 'version 4\.5\.0([ ,]|$)' "$out/lean-version.log"
  run lean-proof "$lean_bin" AudioContracts.lean
  if grep -Ei 'sorryAx|declaration uses .sorry.|error:' "$out/lean-proof.log"; then
    echo "Lean proof audit failed"; exit 1
  fi
)
git diff --quiet && git diff --cached --quiet
printf 'All scripted checks returned zero. Inspect compiler warnings, axioms, signatures and physical gates separately.\n'
