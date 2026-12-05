"""M8.7d: bounded aligned HPSS base mixer; experimental protection policy."""
from typing import NamedTuple
import numpy as np

FRAME = 240
BLOCK = 512
CONTEXT = 4352
CAPACITY = CONTEXT + 2*BLOCK
MAX_GAIN = .50
VOICED_GAIN = .25


class Policy(NamedTuple):
    gain: float
    reason: str


def frame_policy(end, periodic, broadband):
    """Evidence is not speech identity. Missing data always bypasses."""
    if type(end) is not int or end <= 0 or end % FRAME:
        raise ValueError('invalid frame end')
    for row, fields in ((periodic, ('periodic','held')),
                        (broadband, ('distributed','sustained','held'))):
        if row is not None and (getattr(row,'end_sample',None) != end or
                any(type(getattr(row,k,None)) is not bool for k in fields)):
            raise ValueError('misaligned or invalid protective evidence')
    if periodic is None or broadband is None:
        return Policy(0.,'missing')
    if broadband.distributed or broadband.held:
        return Policy(0.,'broadband_veto')
    if periodic.periodic or periodic.held:
        return Policy(VOICED_GAIN,'periodic_protection')
    # Positive event/acoustic mask, not negative speech evidence, is
    # necessary for correction. Unknown speech still gets a capped gain.
    return Policy(MAX_GAIN,'unclassified_capped')


def _weights(x, n, limit):
    a = np.asarray(x)
    if (a.shape != (n,) or a.dtype.kind not in 'fiu' or
            not np.all(np.isfinite(a)) or np.any((a<0)|(a>limit))):
        raise ValueError('invalid correction weights')
    return a.astype(np.float64)


def frame_weight(start, mask, periodic, broadband):
    """Apply policy to one absolute 5 ms candidate frame; partial EOF dry."""
    if type(start) is not int or start<0 or start%FRAME:
        raise ValueError('invalid frame start')
    m = np.asarray(mask)
    if m.ndim!=1 or not 0<len(m)<=FRAME:
        raise ValueError('invalid mask frame')
    m = _weights(m,len(m),1.)
    if len(m)<FRAME:
        return np.zeros(len(m)),Policy(0.,'partial_eof')
    p = frame_policy(start+FRAME,periodic,broadband)
    return m*p.gain,p


class AlignedBaseMixer:
    """Join finalized raw/weight chunks and HPSS blocks by absolute offset.

    Caller queues raw/weights before feeding the same raw to HPSS and
    consumes each emitted reference block. No audio or event device access.
    On overflow of the candidate PCM range, bypass that sample exactly.
    """
    def __init__(self):
        self.received = self.emitted = self.high_water = self.overflow_bypassed = 0
        self._raw = np.empty(0,dtype='<i2')
        self._weight = np.empty(0,np.float64)
        self.closed = False

    def push_input(self,start,raw,weight):
        if self.closed:
            raise RuntimeError('mixer closed')
        x = np.asarray(raw)
        if (type(start) is not int or start!=self.received or x.ndim!=1
                or x.dtype!=np.dtype('<i2') or not 0<len(x)<=BLOCK):
            raise ValueError('invalid or noncontiguous PCM input')
        w = _weights(weight,len(x),MAX_GAIN)
        if len(self._raw)+len(x)>CAPACITY:
            raise ValueError('mixer capacity exceeded')
        self._raw = np.concatenate((self._raw,x))
        self._weight = np.concatenate((self._weight,w))
        self.received += len(x)
        self.high_water = max(self.high_water,len(self._raw))

    def consume(self,start,reference):
        if self.closed:
            raise RuntimeError('mixer closed')
        ref = np.asarray(reference)
        if (type(start) is not int or start!=self.emitted or ref.ndim!=1
                or not 0<len(ref)<=min(BLOCK,len(self._raw)) or ref.dtype.kind not in 'fiu'
                or not np.all(np.isfinite(ref))):
            raise ValueError('invalid or noncontiguous HPSS reference')
        n=len(ref)
        raw,w=self._raw[:n],self._weight[:n]
        with np.errstate(over='ignore',invalid='ignore'):
            candidate=np.rint(raw.astype(np.float64)-32768.*(w*ref.astype(np.float64)))
        valid=(w>0)&np.isfinite(candidate)&(candidate>=-32768)&(candidate<=32767)
        out=raw.copy()
        out[valid]=candidate[valid].astype('<i2')
        self.overflow_bypassed += int(np.count_nonzero((w>0)&~valid))
        if not np.array_equal(out[w==0],raw[w==0]):
            raise RuntimeError('off-mask PCM changed')
        self._raw=self._raw[n:].copy()
        self._weight=self._weight[n:].copy()
        self.emitted+=n
        return start,out

    def finish(self):
        if self.closed:
            raise RuntimeError('mixer closed')
        if self.emitted!=self.received:
            raise ValueError('unconsumed PCM; cannot finish')
        self.closed=True
