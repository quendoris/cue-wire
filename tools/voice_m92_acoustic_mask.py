"""Opt-in audio-only onset candidates, not keyboard or speech identification."""
from typing import NamedTuple
import math
import numpy as np

FRAME = 48
LOOKAHEAD = 1152
ATTACK = 144
TAIL = 1680
RELEASE = 384
SCALE = 0.5


class AcousticBlock(NamedTuple):
    start: int
    mask: np.ndarray
    status: str


class AcousticMaskStream:
    """Same 1 ms output grid and 24 ms lookahead as event mask.

    A candidate is the first positive transient row after two known
    negative rows. Unknown evidence never creates an onset. No events.
    """
    def __init__(self):
        self.received = self.cursor = self.onsets = self.high_water = 0
        self.closed = False
        self.previous = (None, None)
        self.rows = {}
        self.peaks = []

    def advance(self, watermark, events):
        raise RuntimeError('audio-only mask does not accept device events')

    def _emit(self, eof=False):
        a, b = self.cursor, self.cursor + FRAME
        m = np.zeros(FRAME, np.float64)
        if not eof and self.rows.get(b) is not None:
            x = np.arange(a,b,dtype=np.int64)
            for p in self.peaks:
                lo, hi = p-ATTACK, p+TAIL
                if lo>=b or hi<=a: continue
                shape = np.clip(np.minimum((x-lo)/ATTACK,(hi-1-x)/RELEASE),0.,1.)
                np.maximum(m, SCALE*shape, out=m)
        m.setflags(write=False)
        self.cursor = b
        self.rows.pop(b, None)
        self.peaks = [p for p in self.peaks if p+TAIL>b]
        return AcousticBlock(a,m,'acoustic' if np.any(m) else 'dry')

    def push(self,row):
        if self.closed: raise RuntimeError('acoustic mask closed')
        end = self.received + FRAME
        value = None
        if row is not None:
            if (type(row.end_sample) is not int or row.end_sample!=end or
                    not math.isfinite(row.rms) or row.rms<0):
                raise ValueError('invalid acoustic row')
            value = row.transient
            if value is not None and (type(value) is not bool or row.background is None or
                    row.threshold is None or not math.isfinite(row.background) or
                    not math.isfinite(row.threshold) or row.background<0 or
                    row.threshold<=0 or value!=(row.rms>=row.threshold)):
                raise ValueError('inconsistent acoustic row')
            if value is None and (row.background is not None or row.threshold is not None):
                raise ValueError('inconsistent unknown acoustic row')
        if value is True and self.previous == (False,False):
            self.peaks.append(end-FRAME)
            self.onsets+=1
        self.previous = (self.previous[1], value)
        self.rows[end] = value
        self.received = end
        self.high_water=max(self.high_water,len(self.rows)+len(self.peaks))
        if len(self.rows)>25 or len(self.peaks)>64:
            raise RuntimeError('acoustic mask bound violated')
        return [self._emit()] if self.received-self.cursor>=FRAME+LOOKAHEAD else []

    def finish(self):
        if self.closed: raise RuntimeError('acoustic mask closed')
        out=[]
        while self.cursor<self.received: out.append(self._emit(eof=True))
        self.rows.clear();self.peaks.clear();self.closed=True
        return out
