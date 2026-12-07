"""Bounded, read-only mixer projection snapshots; not a PCM recorder."""
import math
import re
import struct
from dataclasses import dataclass
import cuewire_console as protocol

@dataclass(frozen=True)
class Snapshot:
    cursor:int
    voice:tuple[float,...]
    music:tuple[float,...]


def parse(reply:str)->Snapshot:
    p=reply.split()
    if len(p)!=5 or p[:2]!=["OK","scope-v1"] or not re.fullmatch(r"[0-9]{1,20}",p[2]):
        raise ValueError("scope unavailable")
    cursor=int(p[2])
    if not 576<=cursor<2**64:raise ValueError("invalid scope cursor")
    channels=[]
    for field in p[3:]:
        if not re.fullmatch(r"[0-9a-f]{768}",field):raise ValueError("invalid scope channel")
        channel=struct.unpack(">96f",bytes.fromhex(field))
        if not all(math.isfinite(v) and abs(v)<=1 for v in channel):raise ValueError("invalid scope sample")
        channels.append(channel)
    return Snapshot(cursor,*channels)


def read()->Snapshot:
    return parse(protocol.request("scope",timeout_seconds=.15))
