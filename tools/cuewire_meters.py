"""Opt-in, RAM-only PCM meter for the existing RAW CueWire graph.

Two exact Audio/Source taps, no playback, no files, no network, no device
default changes. No worker thread or daemon. Use only within the managed
session cgroup; pipe children are closed on leaving the view or session.
Independent music-send and processed voice are NOT available in v0.1.
"""
from __future__ import annotations

from array import array
from dataclasses import dataclass
import math
import json
import os
import re
import secrets
import subprocess
import time

RATE=48000
WINDOW=4800
BLOCK_BYTES=WINDOW*4
STALE_S=.75
MAX_READ=BLOCK_BYTES*4
ENVELOPE_SAMPLES=960 # 20ms at 48kHz
HISTORY_BINS=300 # legacy renderer geometry only
FRAME_BIN_SAMPLES=48 # 1ms at 48kHz; 100 peaks per current window
NAME=re.compile(r"[A-Za-z0-9._-]{1,160}\Z")


class MeterError(RuntimeError):
    pass


@dataclass(frozen=True)
class Level:
    rms:float
    peak:float
    full_scale:int
    received:float
    envelope:tuple[float,...]=()
    frame_peaks:tuple[float,...]=()
    folded:tuple[float,...]=()


def dbfs(value:float)->float:
    return 20*math.log10(value) if value>0 else -math.inf



def folded_frame(samples)->tuple[float,...]:
    """Measured even part of a short, optionally phase-triggered window.

    Decimated correlation is only a display pitch cue, not an audio filter.
    For unreliable periodicity keep a fixed 12 ms window. No normalization.
    """
    step=8
    coarse=samples[::step]
    tail=coarse[-240:]
    energy=math.fsum(x*x for x in tail)
    period=0
    if energy>1e-12:
        scores=[]
        for lag in range(5,76):
            other=coarse[-240-lag:-lag]
            e=math.fsum(x*x for x in other)
            scores.append(math.fsum(x*y for x,y in zip(tail,other))/math.sqrt(energy*e) if e>1e-12 else 0.)
        best=max(scores)
        if best>=.8:
            for i in range(1,len(scores)-1):
                if scores[i]>=max(.8,best-.04) and scores[i]>=scores[i-1] and scores[i]>=scores[i+1]:
                    period=(i+5)*step
                    break
    half=2*period if period else 288
    center=len(samples)-half
    if period:
        # Center between adjacent samples; choose the latest-window
        # positive crest from actual data, no reconstructed oscillator.
        center=max(range(center-period,center+1),
                   key=lambda i:samples[i-1]+samples[i])
    return tuple((samples[center-half+i]+samples[center+half-1-i])*.5
                 for i in range(half))

def measure(raw:bytes,now:float)->Level:
    if len(raw)!=BLOCK_BYTES:
        raise MeterError("Expected exactly 100ms of mono f32 PCM")
    samples=array("f")
    samples.frombytes(raw)
    if not all(math.isfinite(x) for x in samples):
        raise MeterError("Nonfinite PCM; meter refused")
    fine=tuple(max(abs(x) for x in samples[i:i+FRAME_BIN_SAMPLES])
               for i in range(0,WINDOW,FRAME_BIN_SAMPLES))
    coarse_size=ENVELOPE_SAMPLES//FRAME_BIN_SAMPLES
    coarse=tuple(max(fine[i:i+coarse_size])
                 for i in range(0,len(fine),coarse_size))
    return Level(
        math.sqrt(math.fsum(x*x for x in samples)/WINDOW),
        max(abs(x) for x in samples),
        sum(abs(x)>=1.0 for x in samples),now,
        coarse,fine,folded_frame(samples),
    )


def dump_graph()->list[dict]:
    try:
        result=subprocess.run(["pw-dump"],stdin=subprocess.DEVNULL,
                              capture_output=True,timeout=.8,check=False)
        if result.returncode or len(result.stdout)>8*1024*1024:
            raise MeterError("PipeWire graph unavailable")
        graph=json.loads(result.stdout)
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        raise MeterError("Cannot inspect PipeWire graph") from exc
    if not isinstance(graph,list):
        raise MeterError("Unexpected PipeWire graph")
    return graph


def props(row:dict)->dict:
    return row.get("info",{}).get("props",{})


def source(graph:list[dict],name:str)->tuple[int,str]:
    if not NAME.fullmatch(name):
        raise MeterError("Invalid source name")
    matches=[row for row in graph if row.get("type")=="PipeWire:Interface:Node"
             and props(row).get("node.name")==name
             and props(row).get("media.class")=="Audio/Source"]
    if len(matches)!=1:
        raise MeterError("Source absent or ambiguous: "+name)
    row=matches[0]
    serial=str(props(row).get("object.serial",""))
    if not serial.isdecimal() or not isinstance(row.get("id"),int):
        raise MeterError("Source identity unavailable")
    return row["id"],serial


def capture_command(serial:str,name:str)->list[str]:
    if not serial.isdecimal() or not NAME.fullmatch(name):
        raise MeterError("Invalid capture target")
    properties={"node.name":name,"node.dont-fallback":True,
                "node.dont-reconnect":True,"node.dont-move":True,
                "state.restore-props":False}
    return ["pw-record","--raw","--format=f32","--rate=48000",
            "--channels=1","--channel-map=mono","--latency=50ms",
            "--volume=1","--target="+serial,
            "--properties="+json.dumps(properties,separators=(",",":")),"-"]


def linked(graph:list[dict],target:int,serial:str,name:str)->bool:
    # Refuse reused node IDs or a capture stream linked to any other source.
    if not any(row.get("id")==target and
               str(props(row).get("object.serial",""))==serial
               for row in graph if row.get("type")=="PipeWire:Interface:Node"):
        return False
    nodes=[row["id"] for row in graph if
           row.get("type")=="PipeWire:Interface:Node"
           and props(row).get("node.name")==name]
    if len(nodes)!=1:
        return False
    origins={row["info"].get("output-node-id") for row in graph
             if row.get("type")=="PipeWire:Interface:Link"
             and row.get("info",{}).get("input-node-id")==nodes[0]}
    return origins=={target}


class Tap:
    def __init__(self,target:int,serial:str,name:str):
        self.target=target
        self.serial=serial
        self.name=name
        self.pending=bytearray()
        self.level:Level|None=None
        self.child=None
        try:
            self.child=subprocess.Popen(capture_command(serial,name),
                                        stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL,
                                        bufsize=0)
            os.set_blocking(self.child.stdout.fileno(),False)
        except BaseException:
            self.close()
            raise

    def pump(self,now:float)->bool:
        if self.child is None or self.child.poll() is not None:
            self.level=None
            raise MeterError("Measurement stream exited")
        try:
            data=os.read(self.child.stdout.fileno(),MAX_READ)
        except BlockingIOError:
            return False
        if not data:
            self.level=None
            raise MeterError("Measurement stream closed")
        self.pending.extend(data)
        changed=False
        while len(self.pending)>=BLOCK_BYTES:
            raw=bytes(self.pending[:BLOCK_BYTES])
            del self.pending[:BLOCK_BYTES]
            self.level=measure(raw,now)
            changed=True
        return changed

    def current(self,now:float)->Level|None:
        if self.level is None or now-self.level.received>STALE_S:
            return None
        return self.level

    def close(self)->None:
        self.level=None
        self.pending.clear()
        child=self.child
        self.child=None
        if child is not None:
            try:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=.5)
            finally:
                if child.stdout is not None:
                    child.stdout.close()


class Meters:
    def __init__(self,mic:str,virtual:str):
        if mic==virtual or not virtual.startswith("cuewire.microphone."):
            raise MeterError("Expected distinct physical and CueWire sources")
        self.taps=[]
        self.graph_checked=0.0
        graph=dump_graph()
        identities=[source(graph,n) for n in (mic,virtual)]
        token=secrets.token_hex(6)
        try:
            for i,(target,serial) in enumerate(identities):
                self.taps.append(Tap(target,serial,f"cuewire.meter.{token}.{i}"))
            deadline=time.monotonic()+2.0
            while True:
                graph=dump_graph()
                if all(linked(graph,t.target,t.serial,t.name) for t in self.taps):
                    self.graph_checked=time.monotonic()
                    break
                if time.monotonic()>=deadline:
                    raise MeterError("Exact capture links not verified")
                time.sleep(.05)
        except BaseException:
            self.close()
            raise

    def pump(self,now:float)->bool:
        # Recheck actual links periodically; never label a fallback as
        # the virtual microphone. Bounded query, no persistent graph watcher.
        if now-self.graph_checked>=2.0:
            graph=dump_graph()
            if not all(linked(graph,t.target,t.serial,t.name) for t in self.taps):
                raise MeterError("Capture link changed; measurement stopped")
            self.graph_checked=time.monotonic()
        changed=False
        for tap in self.taps:
            changed=tap.pump(now) or changed
        return changed

    def current(self,now:float)->tuple[Level|None,Level|None]:
        if len(self.taps)!=2:
            return None,None
        return self.taps[0].current(now),self.taps[1].current(now)

    def close(self)->None:
        taps,self.taps=self.taps,[]
        error=None
        for tap in taps:
            try:tap.close()
            except (OSError,subprocess.TimeoutExpired) as exc:
                error=exc
        if error is not None:
            raise MeterError("Meter child cleanup failed") from error


def label(value:float)->str:
    d=dbfs(value)
    return "-inf" if d==-math.inf else f"{d:+.1f}"


def bar(level:Level|None,width:int)->str:
    width=max(0,width)
    if level is None:
        return " " * width
    # A linear dB scale from -60 to 0 dBFS, not linear PCM amplitude.
    def pos(v):
        return min(width,max(0,round((dbfs(v)+60)*width/60))) if v>0 else 0
    rms,peak=pos(level.rms),pos(level.peak)
    chars=["━" if i<rms else "─" for i in range(width)]
    if peak and peak>rms:
        chars[peak-1]="│"
    return "".join(chars)
