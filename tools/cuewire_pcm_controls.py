"""M8.3a gain control: requested targets from the engine, never guesses."""
import re
from dataclasses import dataclass
import cuewire_console as protocol

NAMES=("voice","local","send","master")
PATTERN=re.compile(
    r"OK pcm=experimental voice=([0-9]{1,5}) local=([0-9]{1,5}) "
    r"send=([0-9]{1,5}) master=([0-9]{1,5}) "
    r"effective=([0-9]\.[0-9]{6}),([0-9]\.[0-9]{6}),"
    r"([0-9]\.[0-9]{6}),([0-9]\.[0-9]{6}) "
    r"clock=([0-9]{1,20}) underruns=([0-9]{1,20})\Z",re.ASCII)

@dataclass(frozen=True)
class Gains:
    targets:tuple[int,...]
    effective:tuple[float,...]
    clock:int
    underruns:int

def parse(reply):
    m=PATTERN.fullmatch(reply)
    if m is None:
        raise protocol.ConsoleError("PCM gain report unavailable")
    targets=tuple(int(x) for x in m.groups()[:4])
    effective=tuple(float(x) for x in m.groups()[4:8])
    if any(x>10000 for x in targets) or any(x>1 for x in effective):
        raise protocol.ConsoleError("PCM gain report out of range")
    return Gains(targets,effective,int(m[9]),int(m[10]))

def read():
    return parse(protocol.request("gains",timeout_seconds=.5))

def set_gain(index,target):
    if not 0<=index<4 or not isinstance(target,int) or not 0<=target<=10000:
        raise protocol.ConsoleError("Invalid PCM gain")
    name=NAMES[index]
    reply=protocol.request(f"gain {name} {target}",timeout_seconds=.5)
    if reply!=f"OK gain {name} target={target}":
        raise protocol.ConsoleError("PCM gain not acknowledged")
    state=read()
    if state.targets[index]!=target:
        raise protocol.ConsoleError("PCM gain target changed before readback")
    return state
