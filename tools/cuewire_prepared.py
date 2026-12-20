#!/usr/bin/env python3
"""Verify and run CueWire from a prepared checkout. Use ./run --prepare to build."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time

# Translate Bash's launch timestamp to the monotonic clock once, then use
# that clock across exec and systemd scope boundaries.
def launch_start():
    now = time.monotonic_ns()
    sec, _, us = os.environ.pop("CUEWIRE_SHELL_START", "").replace(",", ".").partition(".")
    if sec.isdecimal() and len(sec) <= 12 and us.isdecimal() and len(us) == 6:
        age = time.time_ns() - (int(sec) * 1_000_000 + int(us)) * 1000
        if 0 <= age <= min(now, 600_000_000_000):
            return now - age
    return now


START_NS = launch_start()

sys.dont_write_bytecode = True
import cuewire_bootstrap as bootstrap
import cuewire_session as session

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".audit" / "prepared-runtime"
BIN = ROOT / "target" / "release" / "cuewire"
BRIDGE = WORK / "native-bridge"
MANIFEST = WORK / "manifest.json"


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def revision():
    head = bootstrap.checked(["git", "rev-parse", "HEAD"],
                             cwd=ROOT, capture=True).stdout.strip()
    bootstrap.checked(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT)
    return head


def secure_work():
    if WORK.is_symlink() or WORK.parent.is_symlink():
        raise RuntimeError("Refusing symlink prepared runtime")
    s = WORK.stat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) != 0o700:
        raise RuntimeError("Prepared runtime must be owned and mode 0700")


def prepare(a):
    # Explicit installation only. This is not an audio session.
    import cuewire_dynamic_hotkeys as hotkeys
    with hotkeys.runtime_lock(session.socket_path().parent):
        session.refuse_existing(recover_stale=True)
        _prepare_locked(a)


def _prepare_locked(a):
    head = revision()
    missing = [c for c in (*bootstrap.HOST, "git") if not shutil.which(c)]
    if missing:
        raise RuntimeError("Missing host prerequisites: " + ", ".join(missing))
    if WORK.parent.is_symlink():
        raise RuntimeError("Refusing symlink .audit")
    WORK.parent.mkdir(mode=0o700, exist_ok=True)
    # Preserve previous/partial installs on an explicit refresh.
    if WORK.is_symlink():raise RuntimeError("Refusing symlink prepared runtime")
    if WORK.exists():
        secure_work()
        if not a.refresh:
            raise RuntimeError("Runtime already exists. Use ./run --prepare --refresh to keep and replace it")
        old=WORK.with_name(WORK.name+"-old-"+str(time.time_ns()))
        WORK.rename(old)
        print("[cuewire/prepared] Previous runtime retained at "+str(old))
    WORK.mkdir(mode=0o700)
    secure_work()
    python = bootstrap.reference_python(ROOT, WORK, a.acoustic_python,
                                        a.wheelhouse, a.force_private_python)
    env = os.environ.copy()
    env.update(CARGO_TARGET_DIR=str(ROOT / "target"), CARGO_NET_OFFLINE="true",
               PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1")
    import shlex
    flags = shlex.split(bootstrap.checked(
        ["pkg-config", "--cflags", "--libs", "libpipewire-0.3"], capture=True).stdout)
    bootstrap.checked(["cargo", "build", "--release", "--locked", "--offline"],
                      cwd=ROOT, env=env)
    bootstrap.build_bridge(ROOT, BRIDGE, flags, env)
    if revision() != head:
        raise RuntimeError("Source revision changed during preparation")
    executables = (BIN, BRIDGE) if python is None else (BIN, BRIDGE, python)
    for p in executables:
        if not p.is_file() or not os.access(p, os.X_OK):
            raise RuntimeError("Missing prepared executable: " + str(p))
    record = {"schema": 2, "commit": head, "engine_sha256": digest(BIN),
              "bridge_sha256": digest(BRIDGE), "dsp": "native"}
    if python is not None:
        record.update(schema=1, dsp="reference", python=str(python.absolute()),
                      python_executable_sha256=digest(python), pins=bootstrap.PINS)
    pending = WORK / "manifest.pending"
    with pending.open("x") as f:
        json.dump(record, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(pending, MANIFEST)
    print("[cuewire/prepared] Prepared explicit runtime: " + str(MANIFEST))


def run(a):
    # No compiler, pip, installer, implicit repair or network in this path.
    started=time.monotonic_ns()
    if not WORK.exists():raise RuntimeError("Run ./run --prepare once in the Git checkout")
    secure_work()
    if MANIFEST.is_symlink() or not MANIFEST.is_file():
        raise RuntimeError("Incomplete runtime. Use ./run --prepare --refresh")
    data = json.loads(MANIFEST.read_text())
    native = data.get("schema") == 2 and data.get("dsp") == "native"
    reference = (data.get("schema") == 1 and data.get("pins") == bootstrap.PINS
                 and data.get("dsp", "reference") == "reference")
    if not (native or reference) or data.get("commit") != revision():
        raise RuntimeError("Prepared runtime is stale. Use ./run --prepare --refresh")
    artifacts = [(BIN, "engine_sha256"), (BRIDGE, "bridge_sha256")]
    if reference:
        artifacts.append((Path(data["python"]), "python_executable_sha256"))
    for p, key in artifacts:
        if not p.is_absolute() or not p.is_file() or not os.access(p, os.X_OK) or digest(p) != data[key]:
            raise RuntimeError("Prepared executable missing or changed: " + str(p))
    args = [sys.executable, str(session.SCRIPT), "--run", "--workspace",
            "--hotkeys", "--pcm", "--normalize", "--acoustic",
            "--acoustic-bridge", str(BRIDGE),
            "--latency-ms", str(a.latency_ms)]
    args.extend(["--native-dsp"] if native else ["--acoustic-python", data["python"]])
    for cue in getattr(a,"cue",()):
        args.extend(["--cue",cue])
    for name in ("library_dir", "mic", "monitor"):
        value = getattr(a, name)
        if value is not None:
            args.extend(["--" + name.replace("_", "-"), value])
    for flag in ("mono", "no_motion"):
        if getattr(a, flag):
            args.append("--" + flag.replace("_", "-"))
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1",
                      CUEWIRE_START_NS=str(START_NS),
                      CUEWIRE_VERIFIED_NS=str(time.monotonic_ns()),
                      CUEWIRE_PREPARED_REVISION=data["commit"],
                      CUEWIRE_PREPARED_ENGINE_SHA256=data["engine_sha256"])
    print(f"[cuewire/prepared] Verified prepared executables in {(time.monotonic_ns()-started)/1e9:.3f}s", flush=True)
    if native:
        # Already in the guardian interpreter. Only the inner scope
        # needs a separate process.
        return session.main(args[2:])
    os.execv(sys.executable, args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    p = modes.add_parser("prepare")
    p.add_argument("--refresh",action="store_true",help="retain the previous runtime in .audit and rebuild")
    p.add_argument("--wheelhouse")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--acoustic-python")
    choice.add_argument("--force-private-python", action="store_true")
    p = modes.add_parser("run")
    source=p.add_mutually_exclusive_group()
    source.add_argument("--library-dir")
    source.add_argument("--cue",action="append",default=[])
    p.add_argument("--mic")
    p.add_argument("--monitor")
    p.add_argument("--latency-ms", type=int, default=25)
    p.add_argument("--mono", action="store_true")
    p.add_argument("--no-motion", action="store_true")
    a = parser.parse_args()
    try:
        if a.mode == "prepare":
            prepare(a)
        else:
            return run(a)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        print("[cuewire/prepared] " + str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
