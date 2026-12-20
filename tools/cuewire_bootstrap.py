"""Explicit offline source launch preparation, inside CueWire's owned scope.

The outer guardian creates and removes only its own private runtime directory.
No install into the system or home Python, no downloads, no daemon.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

PINS={"numpy":"2.3.5","scipy":"1.17.0"}
HOST=("bash","systemctl","systemd-run","hyprctl","wpctl","pw-dump",
      "pw-record","pw-play","pw-loopback","ffmpeg","stdbuf","nice","timeout",
      "python3","cargo","rustc","cc","pkg-config")
PROBE="import json,numpy,scipy; print(json.dumps({'numpy':numpy.__version__,'scipy':scipy.__version__}))"

def checked(argv, *, cwd=None, env=None, capture=False):
    try:
        return subprocess.run([str(x) for x in argv],cwd=cwd,env=env,
                              stdin=subprocess.DEVNULL,check=True,
                              stdout=subprocess.PIPE if capture else None,
                              text=True)
    except (OSError,subprocess.CalledProcessError) as exc:
        raise RuntimeError("Preparation failed: "+str(argv[0])) from exc

def runtime_root(root):
    audit=root/".audit"
    if audit.is_symlink():raise RuntimeError("Refuse symlink .audit")
    audit.mkdir(mode=0o700,exist_ok=True)
    base=audit/"launch"
    if base.is_symlink():raise RuntimeError("Refuse symlink runtime parent")
    base.mkdir(mode=0o700,exist_ok=True)
    st=base.stat()
    if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
        raise RuntimeError("Runtime parent must be owned and mode 0700")
    return base

def guarded(root,args,runner,command,scope):
    """Outside scope: own only one directory, clean after verified inactivity."""
    base=runtime_root(root)
    path=Path(tempfile.mkdtemp(prefix="session-",dir=base))
    safe=False
    try:
        return runner(args+["--runtime-dir",str(path)])
    finally:
        try:
            # A failed query is not proof that a scope is inactive.
            p=command(["systemctl","--user","show",scope,
                       "--property=LoadState,ActiveState","--no-pager"])
            state=dict(x.split("=",1) for x in p.stdout.decode().splitlines() if "=" in x)
            safe=(p.returncode==0 and state.get("ActiveState") in ("inactive","failed")
                  and state.get("LoadState") in ("loaded","not-found"))
        except (OSError,RuntimeError,UnicodeError,ValueError):
            safe=False
        if safe:
            shutil.rmtree(path)
            print("[cuewire] Private launch runtime removed",flush=True)
        else:
            print("[cuewire] Scope inactivity not verified; retained "+str(path),file=sys.stderr)

def probe(python):
    try:
        p=subprocess.run([str(python),"-I","-c",PROBE],stdin=subprocess.DEVNULL,
                         capture_output=True,text=True,timeout=15,check=False)
        return p.returncode==0 and json.loads(p.stdout)==PINS
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return False

def trusted_wheels():
    return json.loads((Path(__file__).resolve().parents[1]/"release/wheels-cp314-linux-x86_64.json").read_text())

def wheel_requirements(wheelhouse):
    """Only reviewed direct local wheels, exact names, pins and hashes.
    No requirements options/URLs or untrusted pip configuration accepted.
    """
    root=Path(wheelhouse)
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        raise RuntimeError("Wheelhouse must be an absolute non-symlink directory")
    lock=root/"wheels.json"
    if lock.is_symlink() or not lock.is_file() or lock.stat().st_size>16384:
        raise RuntimeError("Missing or invalid wheels.json")
    try:data=json.loads(lock.read_text())
    except (ValueError,UnicodeError) as exc:raise RuntimeError("Invalid wheel JSON") from exc
    trusted=trusted_wheels()
    if data!=trusted:raise RuntimeError("Wheel manifest differs from pinned upstream hashes")
    if not isinstance(data,dict) or set(data)!=set(PINS):
        raise RuntimeError("Wheel manifest must contain exactly numpy and scipy")
    lines=[]
    for name,version in PINS.items():
        item=data[name]
        if not isinstance(item,dict) or set(item)!={"filename","sha256"}:
            raise RuntimeError("Invalid wheel manifest entry")
        filename,digest=item["filename"],item["sha256"]
        if not isinstance(filename,str) or not re.fullmatch(re.escape(name+"-"+version)+r"-[A-Za-z0-9_.-]+\.whl",filename):
            raise RuntimeError("Wrong wheel name/version")
        if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
            raise RuntimeError("Invalid SHA-256")
        wheel=root/filename
        if not wheel.is_file() or wheel.is_symlink():
            raise RuntimeError("Missing local wheel "+filename)
        with wheel.open("rb") as f:
            actual=hashlib.file_digest(f,"sha256").hexdigest()
        if actual!=digest:raise RuntimeError("Wheel hash mismatch: "+filename)
        lines.append(wheel.as_uri()+" --hash=sha256:"+digest)
    return "\n".join(lines)+"\n"

def choose_python(work,explicit,wheelhouse,force=False):
    if force and explicit:raise RuntimeError("Private Python and explicit Python are mutually exclusive")
    if explicit:
        p=Path(explicit).expanduser()
        if not p.is_absolute() or not probe(p):
            raise RuntimeError("Explicit Python must import pinned numpy/scipy: "+str(PINS))
        return p
    if not force and probe(sys.executable):
        print("[cuewire] Compatible host Python dependencies",flush=True)
        return Path(sys.executable)
    if wheelhouse is None:
        raise RuntimeError("Pinned numpy/scipy missing. Provide --wheelhouse (reviewed local wheels) or --acoustic-python (compatible existing interpreter). No automatic download.")
    requirements=work/"requirements.lock"
    requirements.write_text(wheel_requirements(wheelhouse))
    venv=work/"python"
    print("[cuewire] Installing checked local wheels into private session venv",flush=True)
    checked([sys.executable,"-I","-m","venv","--without-pip",venv])
    # Host pip is needed only for fallback. Its own config and environment
    # are excluded; no index, source builds, dependency resolution or cache.
    env={k:v for k,v in os.environ.items() if not k.startswith("PIP_")}
    env.update(PIP_CONFIG_FILE=os.devnull,PYTHONNOUSERSITE="1")
    p=venv/"bin/python"
    checked([sys.executable,"-I","-m","pip","--isolated","--disable-pip-version-check",
             "--python",p,"install","--no-index","--no-deps","--only-binary=:all:",
             "--no-cache-dir","--require-hashes","-r",requirements],env=env)
    if not probe(p):raise RuntimeError("Private venv failed pinned import check")
    return p

def build_bridge(root,bridge,flags,env):
    checked(["cc","-std=gnu11","-O3","-ffp-contract=off","-pthread",
             "-Wall","-Wextra","-Werror","-DCUEWIRE_NATIVE_DSP","-DBRIDGE_RESERVE=0",
             root/"tools/voice_m91_pw_deadline_bridge.c",root/"tools/cuewire_dsp.c",
             root/"tools/cuewire_dsp_worker.c",*flags,"-lm","-o",bridge],cwd=root,env=env)


def reference_python(root,work,explicit,wheelhouse,force):
    # Old laboratory pipeline only on explicit request. A leftover wheels
    # directory must never silently switch the production DSP.
    if not (explicit or wheelhouse or force):
        return None
    wheels=Path(wheelhouse).resolve() if wheelhouse else root/"release/wheels" if force else None
    return choose_python(work,explicit,wheels,force)


def prepare(root,work,explicit=None,wheelhouse=None,force=False):
    base=runtime_root(root)
    if work.parent!=base or not re.fullmatch(r"session-[A-Za-z0-9_-]+",work.name) or work.is_symlink():
        raise RuntimeError("Invalid guardian runtime path")
    st=work.stat()
    if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700 or any(work.iterdir()):
        raise RuntimeError("Runtime must be fresh, private and empty")
    missing=[cmd for cmd in HOST if not shutil.which(cmd)]
    if missing:raise RuntimeError("Missing host prerequisites: "+", ".join(missing))
    env=os.environ.copy()
    env.update(CARGO_TARGET_DIR=str(work/"cargo"),CARGO_NET_OFFLINE="true",
               PYTHONDONTWRITEBYTECODE="1",OPENBLAS_NUM_THREADS="1")
    os.environ["PYTHONDONTWRITEBYTECODE"]="1"
    os.environ["OPENBLAS_NUM_THREADS"]="1"
    flags=shlex.split(checked(["pkg-config","--cflags","--libs","libpipewire-0.3"],capture=True).stdout)
    python=reference_python(root,work,explicit,wheelhouse,force)
    print("[cuewire] Building native components offline; Super+C cancels",flush=True)
    checked(["cargo","build","--release","--locked","--offline"],cwd=root,env=env)
    bridge=work/"native-bridge"
    build_bridge(root,bridge,flags,env)
    binary=work/"cargo/release/cuewire"
    if not all(p.is_file() and os.access(p,os.X_OK) for p in (binary,bridge)):
        raise RuntimeError("Native build did not produce expected executables")
    return binary,str(python) if python else None,str(bridge)
