"""M8.7c: bounded keyboard acoustic candidate masks, not audio permission."""
from typing import NamedTuple
import math
import numpy as np
from voice_m86_fusion import sample_anchor, KINDS, PRE, POST, HORIZON, MAX_EVENTS
from voice_m87_transient import Evidence, FRAME

SEARCH = 576
LOOKAHEAD = PRE + SEARCH
ATTACK = 144
TAIL = 1680
RELEASE = 384
MAX_ROWS = (POST + SEARCH + LOOKAHEAD)//FRAME + 1


class MaskBlock(NamedTuple):
    start: int
    mask: np.ndarray
    status: str


class EventMaskStream:
    """One tick per 48 samples; input row is Evidence or explicit None.

    Events must already be aligned to the sample clock by the caller.
    Masks are candidates only; separate voice protection is required.
    """
    def __init__(self, origin_ns):
        if type(origin_ns) is not int:
            raise ValueError('integer clock origin required')
        self.origin_ns = origin_ns
        self.watermark = self.received = self.cursor = 0
        self.high_water_rows = 0
        self._rows = {}
        self._events = []
        self.closed = False

    def advance(self, watermark, events):
        if self.closed:
            raise RuntimeError('mask stream closed')
        if (type(watermark) is not int or not self.watermark <= watermark <= self.cursor+HORIZON
                or not isinstance(events, (list, tuple)) or len(events)>MAX_EVENTS):
            raise ValueError('invalid watermark or event batch')
        batch = []
        for event in events:
            if (type(event) is not dict or set(event) != {'kind','t_monotonic_ns'}
                    or event['kind'] not in KINDS):
                raise ValueError('invalid anonymous event')
            anchor = sample_anchor(event['t_monotonic_ns'], self.origin_ns)
            if not self.watermark <= anchor < watermark:
                raise ValueError('late or unsealed event')
            if event['kind'].startswith('keyboard') and anchor+POST>self.cursor:
                batch.append(anchor)
        if len(self._events)+len(batch)>MAX_EVENTS:
            raise ValueError('event capacity exceeded')
        self._events = sorted(self._events+batch)
        self.watermark = watermark

    def _bounds(self, anchor):
        # Search on exclusive evidence watermarks, not estimated peak centers.
        first = ((anchor-SEARCH)//FRAME+1)*FRAME
        last = ((anchor+SEARCH)//FRAME)*FRAME
        rows = [self._rows.get(t) for t in range(first,last+1,FRAME)]
        if any(r is None or r.transient is None for r in rows):
            return 'unknown', None
        positive = [r for r in rows if r.transient]
        if not positive:
            return 'rejected', None
        peak = max(positive,key=lambda r:r.rms).end_sample-FRAME
        return 'confirmed', (max(anchor-PRE,peak-ATTACK), min(anchor+POST,peak+TAIL))

    def _emit(self, eof=False):
        a,b = self.cursor,self.cursor+FRAME
        mask = np.zeros(FRAME,np.float64)
        status = 'none'
        if eof or self.watermark < b+PRE:
            status = 'unknown'
        else:
            x = np.arange(a,b,dtype=np.int64)
            for anchor in self._events:
                if anchor-PRE>=b or anchor+POST<=a:
                    continue
                state,bounds = self._bounds(anchor)
                if state=='unknown':
                    mask.fill(0.)
                    status = 'unknown'
                    break
                if state=='rejected':
                    if status=='none': status='rejected'
                    continue
                status='confirmed'
                lo,hi=bounds
                shape = np.clip(np.minimum((x-lo)/ATTACK,(hi-1-x)/RELEASE),0.,1.)
                np.maximum(mask,shape,out=mask)
        mask.setflags(write=False)
        self.cursor=b
        self._events=[e for e in self._events if e+POST>b]
        cutoff=b-POST-SEARCH
        for t in tuple(self._rows):
            if t<=cutoff: del self._rows[t]
        return MaskBlock(a,mask,status)

    def push(self, row):
        if self.closed:
            raise RuntimeError('mask stream closed')
        end=self.received+FRAME
        if row is not None:
            if (not isinstance(row,Evidence) or type(row.end_sample) is not int
                    or row.end_sample!=end or not math.isfinite(row.rms) or row.rms<0):
                raise ValueError('invalid transient row')
            if row.transient is None:
                if row.background is not None or row.threshold is not None:
                    raise ValueError('inconsistent unknown row')
            elif (type(row.transient) is not bool or row.background is None or row.threshold is None
                    or not math.isfinite(row.background) or not math.isfinite(row.threshold)
                    or row.background<0 or row.threshold<=0 or row.transient!=(row.rms>=row.threshold)):
                raise ValueError('inconsistent transient row')
        self._rows[end]=row
        self.received=end
        self.high_water_rows=max(self.high_water_rows,len(self._rows))
        assert len(self._rows)<=MAX_ROWS
        return [self._emit()] if self.received-self.cursor>=FRAME+LOOKAHEAD else []

    def finish(self):
        if self.closed:
            raise RuntimeError('mask stream closed')
        out=[]
        while self.cursor<self.received:
            out.append(self._emit(eof=True))
        self._rows.clear()
        self._events.clear()
        self.closed=True
        return out
