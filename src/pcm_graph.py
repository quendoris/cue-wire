"""Embedded M8.3a graph verifier. Read-only, no PCM, no graph mutations."""
import ctypes
import json
import os
import signal
import subprocess
import sys
import time


def graph():
    # Single-threaded Linux helper. If this verifier is killed while
    # pw-dump is running, its child must not survive the verifier.
    parent=os.getpid()
    def protect():
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.prctl(1,signal.SIGKILL,0,0,0)!=0 or os.getppid()!=parent:
            os._exit(125)
    r = subprocess.run(["pw-dump"], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=.65, check=True,
                       preexec_fn=protect)
    if len(r.stdout) > 8 * 1024 * 1024:
        raise ValueError("graph too large")
    return json.loads(r.stdout)


def prop(row):
    return row.get("info", {}).get("props", {})


def node(g, name, media):
    rows = [r for r in g if r.get("type") == "PipeWire:Interface:Node"
            and prop(r).get("node.name") == name]
    if len(rows) != 1 or prop(rows[0]).get("media.class") != media:
        raise ValueError("missing, ambiguous or wrong class: " + name)
    row = rows[0]
    serial = str(prop(row).get("object.serial", ""))
    if not serial.isascii() or not serial.isdecimal():
        raise ValueError("missing serial")
    return row["id"], serial


def verify(g, names, serials):
    mic, mix, monitor, capture, send, local = names
    targets = [node(g, n, c) for n,c in zip(
        (mic,mix,monitor), ("Audio/Source","Audio/Sink","Audio/Sink"))]
    if [s for _,s in targets] != serials:
        raise ValueError("target identity changed")
    cap = node(g,capture,"Stream/Input/Audio")[0]
    out = node(g,send,"Stream/Output/Audio")[0]
    loc = node(g,local,"Stream/Output/Audio")[0]
    m,x,l = [i for i,_ in targets]
    links = [(r["info"]["output-node-id"],r["info"]["input-node-id"])
             for r in g if r.get("type")=="PipeWire:Interface:Link"]
    incoming = lambda n: {a for a,b in links if b==n}
    outgoing = lambda n: {b for a,b in links if a==n}
    if (incoming(cap)!={m} or outgoing(out)!={x} or outgoing(loc)!={l}
            or incoming(x)!={out}):
        raise ValueError("PCM links absent, foreign, or duplicated")


def main():
    mode,*args = sys.argv[1:]
    if mode=="resolve":
        g=graph()
        print(" ".join(node(g,n,c)[1] for n,c in zip(
            args,("Audio/Source","Audio/Sink","Audio/Sink"))))
        return
    names, serials = args[:6],args[6:]
    deadline=time.monotonic()+(2.0 if mode=="startup" else 0.0)
    while True:
        try:
            verify(graph(),names,serials)
            return
        except (ValueError,subprocess.SubprocessError,KeyError):
            if time.monotonic()>=deadline:
                raise
            time.sleep(.05)


if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print("M8 graph refused: "+str(e),file=sys.stderr)
        sys.exit(2)
