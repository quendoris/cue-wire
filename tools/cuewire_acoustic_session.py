"""Explicit, scoped acoustic preprocessor for the existing PCM mixer."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import cuewire_crash as crash

SOURCE="cuewire-m91-e-source"
CAPTURE="cuewire-m91-e-capture"


def props(row):
    return row.get("info",{}).get("props",{})


def graph():
    try:
        p=subprocess.run(["pw-dump"],stdin=subprocess.DEVNULL,capture_output=True,
                         timeout=3,check=True)
        if len(p.stdout)>8*1024*1024:raise RuntimeError("Acoustic graph too large")
        rows=json.loads(p.stdout)
        if not isinstance(rows,list):raise RuntimeError("Invalid acoustic graph")
        return rows
    except (subprocess.SubprocessError,ValueError) as exc:
        raise RuntimeError("Cannot inspect acoustic graph") from exc


def own_nodes(rows,physical,owned_pids):
    """Require both F nodes from a client belonging to the native child,
    and the exact physical capture edge. Client names are not identities."""
    nodes=[r for r in rows if r.get("type")=="PipeWire:Interface:Node"]
    clients={r["id"]:props(r) for r in rows if r.get("type")=="PipeWire:Interface:Client"}
    def one(name,media):
        hits=[r for r in nodes if props(r).get("node.name")==name]
        if len(hits)!=1 or props(hits[0]).get("media.class")!=media:return None
        return hits[0]
    src=one(SOURCE,"Audio/Source");cap=one(CAPTURE,"Stream/Input/Audio")
    mic=one(physical,"Audio/Source")
    if src is None or cap is None or mic is None:return False
    try:
        for node in (src,cap):
            c=int(props(node)["client.id"])
            if int(clients[c]["pipewire.sec.pid"]) not in owned_pids:return False
        if props(src).get("node.virtual") not in (True,1,"true"):return False
        incoming={r["info"]["output-node-id"] for r in rows
                  if r.get("type")=="PipeWire:Interface:Link"
                  and r["info"]["input-node-id"]==cap["id"]}
        return incoming=={mic["id"]}
    except (KeyError,ValueError,TypeError):return False


def native_children(pid,binary):
    try:
        pids=Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    except FileNotFoundError:return set()
    found=set()
    for p in pids:
        try:
            if os.path.samefile(f"/proc/{p}/exe",binary):found.add(int(p))
        except (FileNotFoundError,ProcessLookupError):pass
    return found


@contextmanager
def launch(mic,python,bridge):
    from cuewire_session import scope_active,scope_marked
    if not scope_active() or not scope_marked():
        raise RuntimeError("Acoustic preprocessing requires owned CueWire scope")
    native=python is None
    if not native:python=Path(python).expanduser()
    bridge=Path(bridge).resolve(strict=True)
    if not native and (not python.is_absolute() or not python.is_file() or not os.access(python,os.X_OK)):
        raise RuntimeError("Explicit executable acoustic Python path required")
    if not bridge.is_file() or not os.access(bridge,os.X_OK):
        raise ValueError("Explicit executable acoustic bridge required")
    if not mic.startswith("alsa_input."):
        raise RuntimeError("Acoustic mode requires a physical ALSA source")
    fd=crash.open_log("acoustic.log")
    child=lock=None
    try:
        started=time.monotonic()
        if native:
            from voice_m91_terminal import physical_serial
            lock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            lock.bind("\0cuewire-e-"+str(os.getuid()))
            serial=physical_serial(graph(),mic)
            argv=[str(bridge),serial,"0",str(os.getpid()),"--native"]
        else:
            if any(props(r).get("node.name") in (SOURCE,CAPTURE) for r in graph()):
                raise RuntimeError("Existing F nodes; refusing takeover")
            script=Path(__file__).resolve().with_name("voice_m91_terminal.py")
            argv=[str(python),str(script),"--mic",mic,"--bridge",str(bridge),"--acoustic"]
        child=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=fd,stderr=fd,
                               env={**os.environ,"PYTHONFAULTHANDLER":"1","PYTHONUNBUFFERED":"1"})
        crash.event("acoustic-start",child_pid=child.pid,native=native)
        end=time.monotonic()+10
        while time.monotonic()<end:
            if child.poll() is not None:raise RuntimeError("F exited during startup")
            pids={child.pid} if native else native_children(child.pid,bridge)
            if pids and own_nodes(graph(),mic,pids):break
            time.sleep(.04 if pids else .02)
        else:raise RuntimeError("F graph did not acquire exact physical input")
        elapsed=round((time.monotonic()-started)*1000)
        crash.event("acoustic-ready",native_pids=sorted(pids),elapsed_ms=elapsed)
        print(f"[cuewire] Acoustic ready: {elapsed/1000:.3f}s",flush=True)
        yield child
    finally:
        try:
            if child is not None:
                # A normal engine shutdown removes the consumer before
                # we reap this worker. An unrequested exit is still a fault.
                status=child.poll()
                requested=crash.ACTIVE is not None and (crash.ACTIVE/"stop.json").is_file()
                if status is not None and not (requested and status==0):
                    crash.failure("acoustic-premature-exit",returncode=status)
                if child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        crash.failure("acoustic-cleanup-timeout")
                        child.kill();child.wait(timeout=2)
                crash.event("acoustic-cleanup",returncode=child.poll())
                os.lseek(fd,0,os.SEEK_SET)
                # Aggregate diagnostics only, no PCM or input event logs.
                print(os.read(fd,16384).decode("utf-8","replace"),flush=True)
        finally:
            os.close(fd)
            if lock is not None:lock.close()
