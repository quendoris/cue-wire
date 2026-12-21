"""Local, foreground-only crash journal for managed CueWire sessions.

No recorder of audio/keys, no uploader, no background process or restart.
The guardian owns the journal outside the audio scope; processes inside it
only append diagnostics. A pending journal is itself evidence of interruption.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time

ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r"[0-9a-f]{32}\Z")
REASONS = frozenset(("panic", "ctrl-c", "ctrl-d", "exit", "quit", "sigint"))
LOG_LIMIT = 2 * 1024 * 1024
ACTIVE: Path | None = None


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def private_dir(path, *, exact=True):
    m = path.lstat()
    if (not stat.S_ISDIR(m.st_mode) or m.st_uid != os.getuid()
            or (stat.S_IMODE(m.st_mode) != 0o700 if exact else m.st_mode & 0o022)):
        raise RuntimeError("Unsafe crash journal directory: " + str(path))


def base(root=ROOT):
    audit = Path(root) / ".audit"
    audit.mkdir(mode=0o700, exist_ok=True)
    private_dir(audit, exact=False)
    path = audit / "crashes"
    path.mkdir(mode=0o700, exist_ok=True)
    private_dir(path)
    return path


def pending(root, token):
    if not TOKEN.fullmatch(token):
        raise ValueError("Invalid crash journal session token")
    return base(root) / (".pending-" + token)


def open_file(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    m = os.fstat(fd)
    if not stat.S_ISREG(m.st_mode) or m.st_uid != os.getuid() or stat.S_IMODE(m.st_mode) != 0o600:
        os.close(fd)
        raise RuntimeError("Unsafe crash journal file: " + str(path))
    return fd


def write_record(path, data, *, append=False):
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_EXCL)
    fd = open_file(path, flags)
    try:
        raw = (json.dumps(data, ensure_ascii=True, sort_keys=True) + "\n").encode()
        # One append write keeps individual process events together.
        if os.write(fd, raw) != len(raw):
            raise OSError("Incomplete journal write")
    finally:
        os.close(fd)


def event_at(path, name, **fields):
    private_dir(path)
    write_record(path / "events.jsonl",
                 dict(event=name, utc=utc(), monotonic_ns=time.monotonic_ns(),
                      pid=os.getpid(), **fields), append=True)


def event(name, **fields):
    if ACTIVE is not None:
        try:
            event_at(ACTIVE, name, **fields)
        except (OSError, RuntimeError, ValueError):
            pass  # Never stop an active audio session because logging failed.


def first_frame(start, flushed, *, tty_ms, render_ms, write_ms):
    """Record the first flushed interactive screen, even on a clean exit.
    Only numeric offsets and counters leave the private session journal.
    """
    elapsed = (flushed-start)//1_000_000
    event("first-frame", elapsed_ms=elapsed, tty_ms=tty_ms, render_ms=render_ms,
          write_ms=write_ms)
    if ACTIVE is None:
        return
    stages = ("guardian-start", "scope-entered", "hotkeys-ready", "bootstrap-start",
              "bootstrap-finished", "library-validation-start", "library-validation-finished",
              "devices-resolved", "acoustic-start", "acoustic-ready", "engine-start",
              "engine-ready", "library-deferred", "workspace-ready")
    offsets = {}
    report = dict(schema=1, elapsed_ms=elapsed, tty_ms=tty_ms, render_ms=render_ms,
                  write_ms=write_ms, offsets_ms=offsets)
    try:
        private_dir(ACTIVE)
        verified = int(os.environ.get("CUEWIRE_VERIFIED_NS", "0"))
        if start <= verified <= flushed:
            offsets["verified"] = (verified-start)//1_000_000
        fd = open_file(ACTIVE / "events.jsonl", os.O_RDONLY)
        with os.fdopen(fd, "rb") as f:
            for line in f.read(65536).splitlines():
                row = json.loads(line)
                name = row["event"]
                if name not in stages:
                    continue
                offsets[name] = (row["monotonic_ns"]-start)//1_000_000
                if name == "acoustic-start":
                    report["native_dsp"] = int(row.get("native") is True)
                if name == "engine-ready":
                    for key in ("cache_hits", "cache_misses"):
                        report[key] = int(row[key])
                if name == "library-deferred":
                    report["deferred"] = int(row["count"])
        offsets["first-frame"] = elapsed
        audit = ACTIVE.parent.parent
        private_dir(audit, exact=False)
        pending = ACTIVE / "startup.pending"
        write_record(pending, report)
        os.replace(pending, audit / "last-startup.json")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        event("startup-report-unavailable")


def begin(root, token):
    path = pending(root, token)
    path.mkdir(mode=0o700)
    metadata = dict(schema=1, token=token, started_utc=utc(), guardian_pid=os.getpid(),
                    revision=os.environ.get("CUEWIRE_PREPARED_REVISION"),
                    engine_sha256=os.environ.get("CUEWIRE_PREPARED_ENGINE_SHA256"))
    write_record(path / "start.json", metadata)
    event_at(path, "guardian-start")
    return path


def attach(root, token):
    global ACTIVE
    path = pending(root, token)
    private_dir(path)
    ACTIVE = path
    event("scope-entered")


def open_log(name):
    if name not in ("engine.log", "acoustic.log", "launcher.log"):
        raise ValueError("Unknown diagnostic log")
    if ACTIVE is None:
        return os.memfd_create("cuewire-" + name, 0)
    private_dir(ACTIVE)
    return open_file(ACTIVE / name, os.O_RDWR | os.O_CREAT | os.O_APPEND)


def stop_at(path, reason):
    if reason not in REASONS:
        raise ValueError("Unknown stop reason")
    private_dir(path)
    try:
        write_record(path / "stop.json",
                     dict(reason=reason, utc=utc(), monotonic_ns=time.monotonic_ns(),
                          pid=os.getpid()))
    except FileExistsError:
        pass  # First explicit request wins; never rewrite it.


def panic_marker(runtime, token, invocation):
    # XDG_RUNTIME_DIR is normally tmpfs on Arch. Never write to the
    # repository filesystem before an emergency scope kill.
    if not TOKEN.fullmatch(token) or not TOKEN.fullmatch(invocation):
        raise ValueError("Invalid panic identity")
    path=Path(runtime)/("cuewire-stop-"+token+".json")
    try:
        write_record(path,dict(reason="panic",token=token,invocation=invocation,
                               utc=utc(),monotonic_ns=time.monotonic_ns()))
    except FileExistsError:
        pass


def collect_panic(runtime, path, token):
    marker=Path(runtime)/("cuewire-stop-"+token+".json")
    try:
        data=read_record(marker)
    except FileNotFoundError:
        return
    if data.get("reason")!="panic" or data.get("token")!=token or not TOKEN.fullmatch(data.get("invocation","")):
        raise ValueError("Invalid panic marker")
    try:
        write_record(path/"panic.json",data)
    except FileExistsError:
        pass
    stop_at(path,"panic")
    event_at(path,"panic-dispatched",request_monotonic_ns=data["monotonic_ns"])
    marker.unlink()


def stop(reason):
    if ACTIVE is not None:
        try:
            stop_at(ACTIVE, reason)
        except (OSError, RuntimeError, ValueError):
            pass


def failure(name, **fields):
    if ACTIVE is not None:
        try:
            write_record(ACTIVE / "failures.jsonl", dict(event=name, utc=utc(),
                         monotonic_ns=time.monotonic_ns(), pid=os.getpid(), **fields),
                         append=True)
        except (OSError, RuntimeError, ValueError):
            pass


def read_record(path):
    fd = open_file(path, os.O_RDONLY)
    try:
        raw = os.read(fd, 8193)
        if len(raw) > 8192:
            raise ValueError("Oversize journal metadata")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError("Invalid journal metadata")
        return obj
    finally:
        os.close(fd)


def classification(path, result, cleanup_ok, abandoned=False):
    if abandoned:
        return "crash", "guardian-abandoned"
    if not cleanup_ok:
        return "crash", "cleanup-unverified"
    if (path / "failures.jsonl").exists():
        return "crash", "observed-runtime-failure"
    try:
        reason = read_record(path / "stop.json")["reason"]
    except (OSError, RuntimeError, ValueError, KeyError):
        reason = None
    if result in (137, -9):
        if reason=="panic":
            return "normal", "panic"
        # An emergency request during an already-requested graceful exit
        # is still an intentional emergency, not an unsolicited crash.
        try:
            if read_record(path/"panic.json").get("reason")=="panic":
                return "normal","panic"
        except (OSError,RuntimeError,ValueError):
            pass
    if reason == "sigint" and result == 130:
        return "normal", reason
    if reason in ("ctrl-c", "ctrl-d", "exit", "quit") and result == 0:
        return "normal", reason
    return "crash", "unexpected-exit" if reason is None else "exit-after-stop-request"


def trim_log(path):
    # Once all writers are gone, retain a bounded tail of oversized logs.
    fd = open_file(path, os.O_RDWR)
    try:
        size = os.fstat(fd).st_size
        if size > LOG_LIMIT:
            tail = os.pread(fd, LOG_LIMIT, size - LOG_LIMIT)
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            with os.fdopen(os.dup(fd), "wb") as f:
                f.write(f"[cuewire] retained last {len(tail)} of {size} bytes\n".encode())
                f.write(tail)
    finally:
        os.close(fd)


PLAYBACK_FIELDS = (
    "cue_underruns", "music_peak_frames", "pump_gap_us", "capture_gap_us",
    "send_gap_us", "local_gap_us", "send_backlog_frames", "local_backlog_frames",
)
PLAYBACK_LINE = re.compile(rb"^\[cuewire/playback-v1\]" + b"".join(
    b" " + name.encode("ascii") + rb"=([0-9]{1,20})" for name in PLAYBACK_FIELDS
) + rb"$", re.MULTILINE)


def _tail(path):
    fd = open_file(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        size = os.fstat(fd).st_size
        return os.pread(fd, 16384, max(0, size - 16384))
    finally:
        os.close(fd)


def playback_report(path):
    """Keep numeric playback diagnostics after a normal exit, outside the audio loop."""
    try:
        lines = PLAYBACK_LINE.findall(_tail(path / "engine.log"))
        if len(lines) != 1:
            return
        report = dict(zip(PLAYBACK_FIELDS, map(int, lines[0])))
        if any(value >= 2**64 for value in report.values()):
            return
        report["schema"] = 1
        try:
            # Native stderr may contain status lines before the JSON summary.
            tail = _tail(path / "acoustic.log")
            bridge = json.loads(tail[tail.index(b"{"):])
            if (isinstance(bridge, dict) and bridge.get("native_dsp") is True
                    and bridge.get("schema") == "cuewire-M9.1f-deadline-bridge-v1"):
                report["bridge"] = {
                    key: bridge[key] for key in ("clock_warnings", "capture_backpressure_events",
                                                "dry_bypass_frames", "publication_age_max_ns")
                    if type(bridge.get(key)) is int and 0 <= bridge[key] < 2**64
                }
        except (OSError, RuntimeError, ValueError):
            pass  # The mixer summary is useful without the optional microphone bridge.
        audit = path.parent.parent
        private_dir(audit, exact=False)
        pending = path / "playback.pending"
        write_record(pending, report)
        os.replace(pending, audit / "last-playback.json")
    except (OSError, RuntimeError, ValueError):
        pass  # Diagnostic failures must not affect shutdown or cleanup.


def finish(path, result, cleanup_ok, *, abandoned=False):
    """Called only by a lock-owning guardian, never by a live audio worker."""
    private_dir(path)
    kind, reason = classification(path, result, cleanup_ok, abandoned)
    if not cleanup_ok:
        # Writers might still exist. Do not alter or hash their open files.
        event_at(path, "cleanup-unverified", returncode=result)
        return kind, path
    if kind == "normal":
        if reason != "panic":
            playback_report(path)
        shutil.rmtree(path)
        return kind, None
    # If a guardian was killed while finalizing, retain the existing manifest
    # and rebuild hashes after the next verified inactive launch.
    for name in ("engine.log", "acoustic.log", "launcher.log", "events.jsonl", "failures.jsonl"):
        p = path / name
        if p.exists():
            trim_log(p)
    manifest = path / "manifest.json"
    if not manifest.exists():
        write_record(manifest, dict(schema=1, classification=kind, reason=reason,
                     returncode=result, cleanup_verified=cleanup_ok, finished_utc=utc()))
    sums = path / "SHA256SUMS"
    sums.unlink(missing_ok=True)
    fd = open_file(sums, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    with os.fdopen(fd, "w") as f:
        for p in sorted(path.iterdir()):
            if p == sums:
                continue
            source = open_file(p, os.O_RDONLY)
            with os.fdopen(source, "rb") as raw:
                digest = hashlib.file_digest(raw, "sha256").hexdigest()
            f.write(f"{digest}  {p.name}\n")
    token = path.name.removeprefix(".pending-")
    target = path.parent / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + token)
    path.rename(target)
    return kind, target


def recover(root, runtime=None):
    """Only after the caller has verified scope inactivity under its lock."""
    reports = []
    for p in sorted(base(root).glob(".pending-*")):
        token=p.name.removeprefix(".pending-")
        if TOKEN.fullmatch(token):
            if runtime is not None:
                try:collect_panic(runtime,p,token)
                except (OSError,RuntimeError,ValueError,KeyError):pass
            reports.append(finish(p, None, True, abandoned=True)[1])
    return reports
