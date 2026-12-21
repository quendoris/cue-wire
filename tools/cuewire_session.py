#!/usr/bin/env python3
"""CueWire M7.3 single-session supervisor: default-node discovery + TUI.

No default DEVICE changes, no config file edits, no daemons, no auto-start.
Optional --hotkeys registers transient Lua bindings for this session only.
--check is read-only. --run creates ONE transient user systemd scope
holding the Python TUI, Rust engine, and its subprocesses; the existing
tools/cuewire_scope.sh emergency kills that exact marked cgroup.

A physical session is never started unless --run is explicitly specified.
M6-007 remains OFFLINE. This program does not process/capture audio.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import termios
import time

import cuewire_crash as crash
import cuewire_audio as audio

ROOT=Path(__file__).resolve().parents[1]
SCOPE="cuewire-hotkeys.scope"
DESCRIPTION="CueWire Hotkeys Scoped Foreground"
BIN=ROOT/"target/release/cuewire"
SCRIPT=Path(__file__).resolve()
PROFILE=ROOT/".audit"/"cuewire-session-v1.json"
NODENAME=re.compile(r"[A-Za-z0-9._-]{1,160}\Z")
MAX_WPCTL_TEXT=32768
MAX_GRAPH_BYTES=6*1024*1024


class SessionError(RuntimeError):
    pass


class TTYGuardian:
    """Outside-scope TTY restorer survives SIGKILL of inner raw-mode TUI."""
    def __init__(self):
        self.attributes=None
        self.fd=None

    def __enter__(self):
        if sys.stdin.isatty() and sys.stdout.isatty():
            self.fd=sys.stdin.fileno()
            self.attributes=termios.tcgetattr(self.fd)
        return self

    def __exit__(self,exc_type,exc,tb):
        if self.attributes is None:
            return
        try:
            termios.tcsetattr(self.fd,termios.TCSADRAIN,self.attributes)
        finally:
            # If the interior TUI was SIGKILLed, its alternate screen and
            # hidden cursor must be restored by THIS surviving shell owner.
            sys.stdout.write("\x1b[?1006l\x1b[?1000l\x1b[0m\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()


def command(argv:list[str],timeout:float=3.0)->subprocess.CompletedProcess:
    try:
        return subprocess.run(argv,stdin=subprocess.DEVNULL,
                              capture_output=True,timeout=timeout,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise SessionError("command unavailable or timed out: "+argv[0]) from exc


def default_node(alias:str,expected_class:str)->str:
    """Read current default node; never call wpctl set-default or any setter."""
    result=command(["wpctl","inspect",alias],timeout=2.0)
    if result.returncode or len(result.stdout)>MAX_WPCTL_TEXT:
        raise SessionError("WirePlumber default unavailable: "+alias)
    try: text=result.stdout.decode("utf-8")
    except UnicodeError as exc:raise SessionError("invalid wpctl output") from exc
    matches=re.findall(r'(?m)^\s*(?:\*?\s*)?node\.name\s*=\s*"?([^"\n]+)"?\s*$',text)
    # Common wpctl format: '  * node.name = "alsa_input...."'
    if len(matches)!=1:
        raise SessionError("default node.name missing/ambiguous: "+alias)
    name=matches[0].strip().strip('"')
    if not NODENAME.fullmatch(name) or name.startswith("cuewire."):
        raise SessionError("untrusted or virtual default: "+alias)
    # The exact resolved graph media.class is verified separately.
    return name


def graph_nodes()->dict[str,list[dict]]:
    result=command(["pw-dump"],timeout=3.0)
    if result.returncode or len(result.stdout)>MAX_GRAPH_BYTES:
        raise SessionError("PipeWire node enumeration failed")
    try:
        graph=json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError,ValueError) as exc:
        raise SessionError("invalid PipeWire graph JSON") from exc
    if not isinstance(graph,list):raise SessionError("unexpected PipeWire graph")
    out:dict[str,list[dict]]={}
    for item in graph:
        if not isinstance(item,dict):continue
        props=item.get("info",{}).get("props",{}) if isinstance(item.get("info"),dict) else None
        if not isinstance(props,dict):continue
        n=props.get("node.name")
        if isinstance(n,str):out.setdefault(n,[]).append(props)
    return out


def resolve_nodes(mic:str|None,monitor:str|None)->tuple[str,str]:
    mic=mic or default_node("@DEFAULT_AUDIO_SOURCE@","Audio/Source")
    monitor=monitor or default_node("@DEFAULT_AUDIO_SINK@","Audio/Sink")
    if not NODENAME.fullmatch(mic) or not NODENAME.fullmatch(monitor):
        raise SessionError("Invalid explicit device node.name")
    if mic==monitor or mic.startswith("cuewire.") or monitor.startswith("cuewire."):
        raise SessionError("Microphone/output collision or recursive CueWire route")
    nodes=graph_nodes()
    for name,expected in ((mic,"Audio/Source"),(monitor,"Audio/Sink")):
        found=nodes.get(name,[])
        if len(found)!=1 or found[0].get("media.class")!=expected:
            raise SessionError("Device absent, duplicated or wrong media.class: "+name)
        if expected=="Audio/Source" and found[0].get("node.name") != name:
            raise SessionError("Unexpected mic node")
    return mic,monitor


def parse_cues(items:list[str])->list[str]:
    if not items:raise SessionError("At least one explicit --cue N=/absolute/file.wav is required")
    seen=set()
    parsed=[]
    for value in items:
        i,sep,filename=value.partition("=")
        if not sep or not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})",i) or int(i)>=512 or i in seen:
            raise SessionError("Invalid or duplicated track ID; use 0..511")
        seen.add(i)
        p=Path(filename)
        if not p.is_absolute() or not p.is_file() or p.is_symlink():
            raise SessionError("Cue must be an existing, non-symlink absolute file")
        if not audio.supported(p):
            raise SessionError("Unsupported audio extension")
        try:
            size=p.stat().st_size
            if not size:raise SessionError("Empty cue")
            if p.suffix.lower() in (".wav",".wave"):
                with p.open("rb") as source:
                    header=source.read(12)
                if size<=44 or header[:4] not in (b"RIFF",b"RF64") or header[8:12]!=b"WAVE":
                    raise SessionError("Cue must be a nonempty WAV container")
        except OSError as exc:
            raise SessionError("Cannot read cue header") from exc
        # Full format, stream and loudness validation belongs to Rust.
        # No user audio data are loaded or logged by this supervisor.
        parsed.append(f"{i}={p}")
    return parsed


def directory_cues(folder:str)->list[str]:
    """Explicit session-only preparation, never truncate an oversized folder."""
    p=Path(folder).expanduser()
    if not p.is_absolute() or not p.is_dir() or p.is_symlink():
        raise SessionError("Library needs an existing absolute non-symlink directory")
    files=[]
    with os.scandir(p) as entries:
        for i,e in enumerate(entries,1):
            if i>512:raise SessionError("Library directory exceeds 512 entries")
            if audio.supported(e.name) and e.is_file(follow_symlinks=False):
                files.append(Path(e.path))
    files.sort(key=lambda x:(x.name.casefold(),x.name))
    # Preserve IDs across a failed import. Normalized mode verifies each
    # actual file independently before making it available for playback.
    return [f"{i}={path}" for i,path in enumerate(files)]


def restore_pcm_cues(cues:list[str])->list[str]:
    """Prepare persisted group tracks as well as the explicitly selected library."""
    import cuewire_bind_editor as editor
    try:
        groups,_,_=editor.load()
    except FileNotFoundError:
        return cues
    occupied={int(v.partition("=")[0]) for v in cues}
    paths={v.partition("=")[2] for v in cues}
    result=list(cues)
    for path in sorted({p for g in groups for p in g["tracks"]}-paths):
        slot=next((i for i in range(512) if i not in occupied),None)
        if slot is None:raise SessionError("Saved bindings exceed prepared track capacity (512)")
        try:track=parse_cues([f"{slot}={path}"])
        except SessionError:continue
        occupied.add(slot)
        result.extend(track)
    return result


def private_profile_cues()->list[str]:
    """Only a user-owned 0600 JSON file in ignored .audit is accepted."""
    if PROFILE.is_symlink():
        raise SessionError("Refuse symlink local profile")
    try:meta=PROFILE.lstat()
    except FileNotFoundError:return []
    if (not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid()
            or (meta.st_mode & 0o777)!=0o600 or meta.st_size>2*1024*1024):
        raise SessionError("Local profile must be user-owned regular 0600")
    try:
        data=json.loads(PROFILE.read_text(encoding="utf-8"))
    except (OSError,UnicodeError,ValueError) as exc:
        raise SessionError("Corrupt local cue profile") from exc
    if (not isinstance(data,dict) or set(data)!={"schema","cues"}
            or data["schema"]!="cuewire-local-cues-v1"
            or not isinstance(data["cues"],list)
            or not all(isinstance(x,str) for x in data["cues"])):
        raise SessionError("Unsupported cue profile schema")
    return parse_cues(data["cues"])


def write_private_profile(cues:list[str],replace:bool=False)->None:
    """Explicit manual action; atomic private file, never checked into Git."""
    parsed=parse_cues(cues)
    directory=PROFILE.parent
    if directory.is_symlink():
        raise SessionError("Refuse symlink .audit")
    directory.mkdir(mode=0o700,exist_ok=True)
    meta=directory.lstat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode&0o022:
        raise SessionError("Unsafe .audit ownership or permissions")
    if PROFILE.is_symlink() or (PROFILE.exists() and not replace):
        raise SessionError("Profile exists; explicitly use --replace-profile")
    # An owner-only temporary file is atomically renamed into place.
    fd,name=tempfile.mkstemp(prefix=".cuewire-profile-",dir=directory)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as output:
            json.dump({"schema":"cuewire-local-cues-v1","cues":parsed},
                      output,ensure_ascii=True,indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(name,PROFILE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def scope_active()->bool:
    result=command(["systemctl","--user","is-active","--quiet",SCOPE])
    return result.returncode==0


def scope_marked()->bool:
    result=command(["systemctl","--user","show",SCOPE,
                    "--property=Description,Transient","--no-pager"])
    if result.returncode:return False
    rows=dict(x.split("=",1) for x in result.stdout.decode("utf-8","replace").splitlines() if "=" in x)
    return rows.get("Description")==DESCRIPTION and rows.get("Transient")=="yes"


def socket_path()->Path:
    root=os.environ.get("XDG_RUNTIME_DIR")
    if not root or not Path(root).is_absolute():
        raise SessionError("XDG_RUNTIME_DIR missing or not absolute")
    parent=Path(root)
    meta=parent.lstat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode&0o022:
        raise SessionError("Unsafe runtime directory")
    return parent/"cuewire-v0.1.sock"


def refuse_existing(*,recover_stale=False)->None:
    if scope_active():
        raise SessionError("CueWire scope already active; refusing takeover")
    endpoint=socket_path()
    if recover_stale and (endpoint.is_symlink() or endpoint.exists()):
        # Only managed launch/prepare call this while holding runtime_lock.
        import cuewire_dynamic_hotkeys as hotkeys
        if hotkeys.clean_stale_socket():
            print("[cuewire] Recovered stale control socket",flush=True)
    if endpoint.is_symlink() or endpoint.exists():
        raise SessionError("CueWire socket already exists, refusing takeover")


def wait_live(child:subprocess.Popen, mic:str,monitor:str,timeout:float=7.0,*,acoustic_child=None)->None:
    import cuewire_tui_live as live
    started=time.monotonic()
    end=started+timeout
    while time.monotonic()<end:
        if acoustic_child is not None and acoustic_child.poll() is not None:
            raise SessionError("F preprocessing exited during startup")
        if child.poll() is not None:
            raise SessionError("CueWire engine exited during startup")
        state=live.read_live()
        if state.connected:
            if state.mic!=mic or state.monitor!=monitor:
                raise SessionError("Connected engine identity differs from requested devices")
            return
        time.sleep(.025 if time.monotonic()-started<1 else .12)
    raise SessionError(f"CueWire engine did not become ready within {timeout:g} seconds")


def runtime_alive(child:subprocess.Popen,acoustic_child)->bool:
    """A lost acoustic source can also cause pw-record to exit."""
    if acoustic_child is not None:
        status=acoustic_child.poll()
        if status is not None:
            raise SessionError(f"Acoustic bridge exited ({status}). Check acoustic.log and engine.log")
    return child.poll() is None


def stop_engine(child:subprocess.Popen)->None:
    """Try Rust's proper cleanup first, then only the owned child.

    A SIGKILL of the whole scope is available externally when this
    routine cannot complete (Super+C emergency). Never killall/pkill.
    """
    if child.poll() is not None:return
    try:
        import cuewire_tui_live as live
        report=live.read_live()
        if report.connected:
            live.send_live("quit")
    except Exception:
        pass
    try:
        child.wait(timeout=2.5)
        return
    except subprocess.TimeoutExpired:
        child.terminate()
    try:
        child.wait(timeout=1.2)
        return
    except subprocess.TimeoutExpired:
        # The scope is the only reliable owner for descendants.
        command(["systemctl","--user","kill","--kill-whom=cgroup",
                 "--signal=SIGKILL",SCOPE],timeout=2.0)


def diagnostic_tail(fd:int,limit:int=8192)->str:
    """Read the latest anonymous diagnostics without changing the writer offset."""
    end=os.fstat(fd).st_size
    data=os.pread(fd,min(end,limit),max(0,end-limit)).decode("utf-8","replace")
    return "".join(ch if ch.isprintable() or ch=="\n" else " " for ch in data).strip()


def confirmed_cues(cues,response):
    match=re.fullmatch(r"OK prepared-ids (-|[0-9]+(?:,[0-9]+)*)",response)
    if not match:raise SessionError("Invalid prepared track list")
    ids=[] if match[1]=="-" else match[1].split(",")
    available=set(ids)
    if len(available)!=len(ids) or not available.issubset({v.partition("=")[0] for v in cues}):
        raise SessionError("Unexpected prepared track IDs")
    return [v for v in cues if v.partition("=")[0] in available]


def run_inside(mic:str,monitor:str,cues:list[str],latency_ms:int,
               no_motion:bool,mono:bool,workspace:bool=False,pcm:bool=False,normalize:bool=False,acoustic_child=None,library_folder=None,library_watch=None,
               native_dsp:bool=False)->int:
    """Start supervisor and TUI IN THE SAME verified transient cgroup."""
    if not scope_active() or not scope_marked():
        raise SessionError("Refusing direct unscoped internal run")
    refuse_socket=socket_path()
    if refuse_socket.exists() or refuse_socket.is_symlink():
        raise SessionError("Existing CueWire socket at session start")
    if normalize and not pcm:
        raise SessionError("Normalization requires PCM mode")
    command_line=[str(BIN),"run-pcm-normalized" if normalize else "run-pcm" if pcm else "run","--mic",mic,"--monitor",monitor,
                  "--latency-ms",str(latency_ms)]
    for cue in cues:command_line.extend(["--cue",cue])
    # Managed mode spools text diagnostics to the private guardian journal;
    # unmanaged mode falls back to the old anonymous memfd.
    logfd=crash.open_log("engine.log")
    child=None
    try:
        # Only the managed UI can finish imports after showing its first
        # frame. Legacy profiles with duplicate paths need the eager path,
        # because live import admits one ID per path.
        paths={Path(v.partition("=")[2]):int(v.partition("=")[0]) for v in cues}
        defer=normalize and len(paths)==len(cues)
        env={**os.environ,"RUST_BACKTRACE":"1"}
        env.pop("CUEWIRE_LOUDNESS_CACHE",None)
        env.pop("CUEWIRE_DEFER_ANALYSIS",None)
        if defer:env["CUEWIRE_DEFER_ANALYSIS"]="1"
        prepare_timeout=15.0 if defer else max(1900.0,185.0*len(cues)+30.0)
        if normalize and not os.environ.get("CUEWIRE_NO_LOUDNESS_CACHE"):
            try:
                cache=crash.base(ROOT).parent/"loudness-cache-v1"
                cache.mkdir(mode=0o700,exist_ok=True)
                crash.private_dir(cache)
                env["CUEWIRE_LOUDNESS_CACHE"]=str(cache)
            except (OSError,RuntimeError) as exc:
                print("[cuewire] Loudness cache unavailable; measuring tracks: "+str(exc),file=sys.stderr)
        started=time.monotonic()
        child=subprocess.Popen(
            command_line,stdin=subprocess.DEVNULL,
            stdout=logfd,stderr=logfd,env=env)
        crash.event("engine-start",child_pid=child.pid,cue_count=len(cues),normalized=normalize)
        try:
            if acoustic_child is not None:
                wait_live(child,mic,monitor,timeout=prepare_timeout if normalize else 7.0,acoustic_child=acoustic_child)
            elif normalize:
                wait_live(child,mic,monitor,timeout=prepare_timeout)
            else:
                wait_live(child,mic,monitor)
        except SessionError:
            crash.failure("engine-startup-failure",engine_exit=child.poll(),
                          acoustic_exit=acoustic_child.poll() if acoustic_child is not None else None)
            detail=diagnostic_tail(logfd)
            if detail:
                print("CueWire Rust startup diagnostics:\n"+detail,
                      file=sys.stderr)
            raise
        elapsed=round((time.monotonic()-started)*1000)
        details=diagnostic_tail(logfd,2*1024*1024)
        hits=details.count("loudness cache HIT ")
        misses=details.count("loudness cache MISS ")+details.count("deferred analysis cue=")
        crash.event("engine-ready",elapsed_ms=elapsed,cache_hits=hits,cache_misses=misses)
        print(f"[cuewire] Engine ready: {elapsed/1000:.3f}s; loudness cache hits={hits}, misses={misses}",flush=True)
        rejected=set()
        deferred={}
        if normalize:
            import cuewire_console as protocol
            ready=confirmed_cues(cues,protocol.request("prepared-ids",timeout_seconds=1.0))
            if defer:
                ready_ids={int(v.partition("=")[0]) for v in ready}
                deferred={path:n for path,n in paths.items() if n not in ready_ids}
                crash.event("library-deferred",count=len(deferred))
            else:
                rejected={Path(v.partition("=")[2]) for v in set(cues)-set(ready)}
                if rejected:crash.event("library-rejected",count=len(rejected))
            cues=ready
        import cuewire_tui
        # We are in the single emergency-kill cgroup with all engine
        # child processes; TUI stays in THIS foreground process.
        if pcm:
            try:
                return cuewire_tui.run_demo(no_motion=no_motion,mono=mono,
                                            live=True,managed=True,workspace=True,
                                            cues=tuple(cues),engine_alive=lambda:runtime_alive(child,acoustic_child),
                                            restore_state=True,initial_folder=library_folder,
                                            dsp_backend=("native C" if native_dsp else "Python") if acoustic_child is not None else "",
                                            auto_import=normalize,library_watch=library_watch,rejected=rejected,deferred=deferred)
            except RuntimeError as exc:
                crash.failure("tui-runtime-failure",detail=str(exc)[:500],engine_exit=child.poll(),acoustic_exit=acoustic_child.poll() if acoustic_child is not None else None)
                print(f"[cuewire] engine exit={child.poll()} acoustic exit={acoustic_child.poll() if acoustic_child is not None else 'disabled'}",file=sys.stderr,flush=True)
                print("PCM runtime diagnostics:\n"+diagnostic_tail(logfd),file=sys.stderr,flush=True)
                raise
        if workspace:
            return cuewire_tui.run_demo(no_motion=no_motion,mono=mono,
                                        live=True,managed=True,workspace=True,
                                        cues=tuple(cues))
        return cuewire_tui.run_demo(no_motion=no_motion,mono=mono,
                                    live=True,managed=True)
    finally:
        try:
            if child is not None:
                before=child.poll()
                if before is not None and before!=0:
                    crash.failure("engine-exit-before-cleanup",returncode=before)
                stop_engine(child)
                crash.event("engine-cleanup",returncode=child.poll())
                if child.poll() not in (0,None):
                    crash.failure("engine-cleanup-failure",returncode=child.poll())
        finally:
            os.close(logfd)
            if (pcm and child is not None and child.poll() is not None
                    and child.returncode!=0 and scope_active() and scope_marked()):
                # A Rust panic/abort can bypass Drop. On an abnormal
                # PCM exit, kill the marked scope (including ourselves)
                # so the surviving foreground guardian can clean binds.
                sys.stderr.flush()
                command(["systemctl","--user","kill","--kill-whom=cgroup",
                         "--signal=SIGKILL",SCOPE],timeout=2.0)


def run_with_hotkeys(args:list[str])->int:
    """The outer foreground guardian survives inner scope SIGKILL.

    A private runtime lock serializes opt-in launches. The token exists
    before any Lua registration; partial installs are cleaned too.
    """
    import cuewire_dynamic_hotkeys as hotkeys
    runtime=socket_path().parent
    with hotkeys.runtime_lock(runtime):
        return _run_locked(args,runtime)


def _run_locked(args,runtime):
    import secrets
    import cuewire_dynamic_hotkeys as hotkeys
    import cuewire_keymap
    token=secrets.token_hex(16)
    prior={}
    journal=None
    try:
        refuse_existing(recover_stale=True)
        hotkeys.require_lua()
        pending=[p.name.removeprefix(".pending-") for p in crash.base(ROOT).glob(".pending-*")
                 if crash.TOKEN.fullmatch(p.name.removeprefix(".pending-"))]
        rows=hotkeys.recover_handles(hotkeys.bindings(),pending=pending)
        if pending:
            for saved in crash.recover(ROOT,runtime):
                print("[cuewire] Recovered unfinished crash journal: "+str(saved),file=sys.stderr)
        issues=hotkeys.conflicts(cuewire_keymap.read_profile(),rows)
        if issues:raise SessionError("Hotkey conflicts: "+"; ".join(issues))
        journal=crash.begin(ROOT,token)
        crash.ACTIVE=journal
        received_signal=None
        def interrupted(sig,_frame):
            nonlocal received_signal
            received_signal=sig
            raise KeyboardInterrupt
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
            prior[sig]=signal.getsignal(sig)
            signal.signal(sig,interrupted)
        outcome=2
        cleanup_ok=True
        logfd=crash.open_log("launcher.log")
        try:
            with TTYGuardian():
                outcome=subprocess.run(args+["--hotkeys-token",token],check=False,stderr=logfd,
                                       env={**os.environ,"PYTHONFAULTHANDLER":"1"}).returncode
        except KeyboardInterrupt:
            if scope_active() and scope_marked():
                killed=command(["systemctl","--user","kill",
                                "--kill-whom=cgroup","--signal=SIGKILL",
                                SCOPE],timeout=2.0)
                if killed.returncode:
                    crash.failure("guardian-kill-failed",returncode=killed.returncode)
                    cleanup_ok=False
            if received_signal==signal.SIGINT:
                crash.stop("sigint")
            else:
                crash.failure("guardian-interrupted",signal=received_signal)
            outcome=130
        except Exception as exc:
            crash.failure("guardian-exception",error_type=type(exc).__name__,detail=str(exc)[:500])
        finally:
            os.close(logfd)
            # Even a partial Lua install or a killed inner process reaches
            # this surviving foreground owner. No reload, no foreign unbind.
            for sig in prior:
                signal.signal(sig,signal.SIG_IGN)
            # A live analysis may have been interrupted during normal Rust
            # shutdown. Never leave its nice/timeout/ffmpeg children behind.
            try:
                if scope_active():
                    if not scope_marked():
                        # --collect can remove the scope between two queries.
                        # Do not kill anything without its marker. Accept only
                        # an independently verified inactive/failed state.
                        hotkeys.require_inactive()
                    else:
                        killed=command(["systemctl","--user","kill","--kill-whom=cgroup",
                                        "--signal=SIGKILL",SCOPE],timeout=2.0)
                        if killed.returncode:
                            hotkeys.require_inactive()
            except (SessionError,hotkeys.HotkeyError,OSError) as exc:
                print("[cuewire] SCOPE CLEANUP NOT VERIFIED: "+str(exc),file=sys.stderr)
                cleanup_ok=False
                crash.failure("scope-cleanup-failed",detail=str(exc)[:500])
            try:
                hotkeys.release(token)
                print("[cuewire] Temporary hotkeys released and checked")
            except (hotkeys.HotkeyError,OSError) as exc:
                print("[cuewire] HOTKEY CLEANUP NOT VERIFIED: "+str(exc),
                      file=sys.stderr)
                cleanup_ok=False
                crash.failure("hotkey-cleanup-failed",detail=str(exc)[:500])
            try:
                hotkeys.clean_stale_socket()
            except (hotkeys.HotkeyError,OSError) as exc:
                print("[cuewire] Socket cleanup not verified: "+str(exc),
                      file=sys.stderr)
                cleanup_ok=False
                crash.failure("socket-cleanup-failed",detail=str(exc)[:500])
        try:
            crash.collect_panic(runtime,journal,token)
        except (OSError,RuntimeError,ValueError,KeyError) as exc:
            crash.failure("panic-marker-unreadable",detail=str(exc)[:300])
        crash.event("guardian-finished",returncode=outcome,cleanup_verified=cleanup_ok)
        kind,saved=crash.finish(journal,outcome,cleanup_ok)
        if saved is not None:
            print("[cuewire] CRASH REPORT: "+str(saved),file=sys.stderr,flush=True)
        if kind=="crash" and (outcome==0 or not cleanup_ok):
            return 2
        return outcome
    except (hotkeys.HotkeyError,cuewire_keymap.KeymapError) as exc:
        raise SessionError(str(exc)) from exc
    finally:
        for sig,handler in prior.items():
            signal.signal(sig,handler)
        if journal is not None:
            crash.ACTIVE=None


def main(argv:list[str]|None=None)->int:
    global BIN
    ap=argparse.ArgumentParser(description=__doc__)
    modes=ap.add_mutually_exclusive_group(required=True)
    modes.add_argument("--configure",action="store_true",help="explicitly save local 0600 cue profile under ignored .audit")
    modes.add_argument("--check",action="store_true",help="read-only device auto-detect and scope preflight")
    modes.add_argument("--run",action="store_true",help="explicit single foreground scoped engine+TUI")
    modes.add_argument("--inside-scope",action="store_true",help=argparse.SUPPRESS)
    ap.add_argument("--mic",help="explicit MIC node.name; omitted = WirePlumber default")
    ap.add_argument("--monitor",help="explicit SINK node.name; omitted = WirePlumber default")
    ap.add_argument("--cue",action="append",default=[],metavar="N=/absolute/file.wav")
    ap.add_argument("--library-dir",help="local audio directory, up to 512 tracks")
    ap.add_argument("--latency-ms",type=int,default=25)
    ap.add_argument("--no-motion",action="store_true")
    ap.add_argument("--mono",action="store_true")
    ap.add_argument("--workspace",action="store_true",help="opt-in M7.5 tabbed workspace")
    ap.add_argument("--hotkeys",action="store_true",help="explicit temporary global NumPad/keymap and Super+C")
    ap.add_argument("--hotkeys-token",help=argparse.SUPPRESS)
    ap.add_argument("--pcm",action="store_true",help="experimental M8 PCM transport; requires managed hotkeys and workspace")
    ap.add_argument("--normalize",action="store_true",help="measure configured tracks and use fixed per-track gain; requires PCM")
    ap.add_argument("--acoustic",action="store_true",help="explicit F preprocessing inside the managed PCM session")
    ap.add_argument("--native-dsp",action="store_true",help="in-process acoustic C worker")
    ap.add_argument("--acoustic-python",help="absolute path to tested voice-lab Python")
    ap.add_argument("--acoustic-bridge",help="path to tested native v3 bridge")
    ap.add_argument("--bootstrap",action="store_true",help="explicit offline source preparation inside owned scope")
    ap.add_argument("--wheelhouse",help="absolute path to reviewed local wheelhouse; no network")
    ap.add_argument("--force-private-python",action="store_true",help="exercise local wheel fallback even if host imports work")
    ap.add_argument("--runtime-dir",help=argparse.SUPPRESS)
    ap.add_argument("--replace-profile",action="store_true",
                    help="allow explicit overwrite only together with --configure")
    a=ap.parse_args(argv)
    try:
        if a.library_dir is not None and (a.cue or not a.pcm or not (a.run or a.inside_scope)):
            raise SessionError("--library-dir requires managed PCM run and excludes --cue")
        if a.bootstrap and a.run:
            os.environ["CUEWIRE_START_NS"]=str(time.monotonic_ns())
            os.environ.pop("CUEWIRE_VERIFIED_NS",None)
        if a.bootstrap and (not a.acoustic or not a.pcm or not (a.run or a.inside_scope) or not a.workspace or not (a.hotkeys or a.hotkeys_token) or a.acoustic_bridge):
            raise SessionError("--bootstrap requires managed acoustic PCM and builds its own bridge")
        if a.force_private_python and (not a.bootstrap or a.acoustic_python):
            raise SessionError("--force-private-python requires --bootstrap and no explicit Python")
        if a.wheelhouse and not a.bootstrap:
            raise SessionError("--wheelhouse requires --bootstrap")
        if a.runtime_dir and not (a.inside_scope and a.bootstrap and a.hotkeys_token):
            raise SessionError("Internal runtime directory requires scoped bootstrap")
        if a.inside_scope and a.bootstrap and not a.runtime_dir:
            raise SessionError("Scoped bootstrap needs guardian runtime directory")
        if a.native_dsp and (a.bootstrap or not a.acoustic or a.acoustic_python):
            raise SessionError("--native-dsp requires a prepared acoustic bridge only")
        if a.acoustic and (not a.pcm or not (a.run or a.inside_scope) or
                           (not a.bootstrap and (not a.acoustic_bridge or not (a.native_dsp or a.acoustic_python)))):
            raise SessionError("--acoustic requires managed PCM, a bridge and a DSP selection")
        if not a.acoustic and (a.acoustic_python or a.acoustic_bridge):
            raise SessionError("Acoustic paths require --acoustic")
        if a.normalize and not a.pcm:
            raise SessionError("--normalize requires --pcm")
        if a.pcm and not (a.workspace and ((a.run and a.hotkeys) or (a.inside_scope and a.hotkeys_token))):
            raise SessionError("--pcm requires --run --workspace --hotkeys")
        if a.hotkeys and not a.run:
            raise SessionError("--hotkeys requires --run")
        if a.hotkeys_token and not a.inside_scope:
            raise SessionError("Internal hotkey token requires scoped run")
        if not 5<=a.latency_ms<=150:
            raise SessionError("latency-ms must be 5..150")
        if a.replace_profile and not a.configure:
            raise SessionError("--replace-profile requires --configure")
        if a.configure:
            write_private_profile(a.cue,replace=a.replace_profile)
            print("Private local cue profile saved (0600) in ignored .audit")
            print("No PipeWire, socket or Hyprland settings changed")
            return 0
        if a.check:
            cues=parse_cues(a.cue) if a.cue else private_profile_cues()
            mic,monitor=resolve_nodes(a.mic,a.monitor)
            print("Default audio selection (READ ONLY; does NOT change defaults)")
            print("  mic:    "+mic)
            print("  output: "+monitor)
            print("  scope:  "+("ACTIVE" if scope_active() else "inactive"))
            print("  cues:   "+str(len(cues))+" validated")
            if not cues:
                print("  setup:  --configure --cue N=/absolute/audio.wav")
            return 0
        if not a.bootstrap and (not BIN.is_file() or not os.access(BIN,os.X_OK)):
            raise SessionError("Missing compiled target/release/cuewire")
        if a.inside_scope:
            # All potentially lengthy auto-detection and file validation
            # run inside the killable scope, even during initialization.
            if not scope_active() or not scope_marked():
                raise SessionError("Refusing direct unscoped internal run")
            if a.hotkeys_token:
                crash.attach(ROOT,a.hotkeys_token)
                crash.event("hotkeys-install-start")
                import cuewire_dynamic_hotkeys as hotkeys
                import cuewire_keymap
                hotkeys.install(cuewire_keymap.read_profile(),a.hotkeys_token)
                crash.event("hotkeys-ready")
            if a.bootstrap:
                import cuewire_bootstrap as bootstrap
                crash.event("bootstrap-start")
                BIN, a.acoustic_python, a.acoustic_bridge = bootstrap.prepare(ROOT, Path(a.runtime_dir), a.acoustic_python, a.wheelhouse, a.force_private_python)
                crash.event("bootstrap-finished")
            crash.event("library-validation-start")
            folder=a.library_dir
            if a.pcm and folder is None and not a.cue:
                from cuewire_workspace import read_folder
                folder=read_folder() or None
            # Attach before taking the snapshot. Events during startup
            # analysis stay in the kernel queue for the foreground TUI.
            watch=None
            if a.normalize and folder:
                try:watch=audio.DirectoryWatch(folder)
                except OSError as exc:
                    print(f"[cuewire] Library notifications unavailable: {exc}",file=sys.stderr)
            try:
                cues=directory_cues(folder) if folder is not None else (parse_cues(a.cue) if a.cue else private_profile_cues())
                if folder is not None and not a.normalize and cues:cues=parse_cues(cues)
                if a.pcm:cues=restore_pcm_cues(cues)
                crash.event("library-validation-finished",cue_count=len(cues))
                if not cues and not (a.normalize and folder is not None):
                    raise SessionError("No cues configured; use --configure --cue N=/absolute/audio.wav")
                mic,monitor=resolve_nodes(a.mic,a.monitor)
                crash.event("devices-resolved")
                if a.acoustic:
                    import cuewire_acoustic_session as acoustic
                    with acoustic.launch(mic,a.acoustic_python,a.acoustic_bridge) as worker:
                        return run_inside(acoustic.SOURCE,monitor,cues,a.latency_ms,a.no_motion,a.mono,
                                          workspace=True,pcm=True,normalize=a.normalize,acoustic_child=worker,library_folder=folder,
                                          library_watch=watch,native_dsp=a.acoustic_python is None)
                if a.pcm:
                    if a.normalize:
                        return run_inside(mic,monitor,cues,a.latency_ms,a.no_motion,a.mono,workspace=True,pcm=True,normalize=True,library_folder=folder,library_watch=watch)
                    return run_inside(mic,monitor,cues,a.latency_ms,a.no_motion,a.mono,workspace=True,pcm=True,library_folder=folder)
                if a.workspace:
                    return run_inside(mic,monitor,cues,a.latency_ms,
                                      a.no_motion,a.mono,workspace=True)
                return run_inside(mic,monitor,cues,a.latency_ms,
                                  a.no_motion,a.mono)
            finally:
                if watch is not None:watch.close()
        # Managed launches perform orphan checks only after taking the lock.
        if not a.hotkeys:refuse_existing()
        args=["systemd-run","--user","--scope","--collect",
              "--unit="+SCOPE,"--description="+DESCRIPTION,"--",
              sys.executable,str(SCRIPT),"--inside-scope",
              "--latency-ms",str(a.latency_ms)]
        if a.mic:args.extend(["--mic",a.mic])
        if a.monitor:args.extend(["--monitor",a.monitor])
        for cue in a.cue:args.extend(["--cue",cue])
        if a.library_dir is not None:args.extend(["--library-dir",a.library_dir])
        if a.no_motion:args.append("--no-motion")
        if a.mono:args.append("--mono")
        if a.workspace:args.append("--workspace")
        if a.pcm:args.append("--pcm")
        if a.normalize:args.append("--normalize")
        if a.acoustic:
            args.append("--acoustic")
            if a.native_dsp:args.append("--native-dsp")
            if a.acoustic_python:args.extend(["--acoustic-python",a.acoustic_python])
            if a.acoustic_bridge:args.extend(["--acoustic-bridge",str(Path(a.acoustic_bridge).resolve())])
        if a.bootstrap:
            args.append("--bootstrap")
            if a.wheelhouse:args.extend(["--wheelhouse",str(Path(a.wheelhouse).resolve())])
            if a.force_private_python:args.append("--force-private-python")
        # Entire engine + TUI belong to the same emergency cgroup.
        # The invoker stays outside and does not modify other processes.
        if a.hotkeys:
            if a.bootstrap:
                import cuewire_bootstrap as bootstrap
                return bootstrap.guarded(ROOT,args,run_with_hotkeys,command,SCOPE)
            return run_with_hotkeys(args)
        try:
            with TTYGuardian():
                outcome=subprocess.run(args,check=False)
            return outcome.returncode
        except KeyboardInterrupt:
            if scope_active() and scope_marked():
                killed=command(["systemctl","--user","kill",
                                "--kill-whom=cgroup","--signal=SIGKILL",
                                SCOPE],timeout=2.0)
                if killed.returncode:
                    raise SessionError("Interrupted; scoped cgroup kill failed")
            return 130
    except (RuntimeError,OSError) as exc:
        crash.failure("session-exception",error_type=type(exc).__name__,detail=str(exc)[:500])
        print("cuewire-session: "+str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
