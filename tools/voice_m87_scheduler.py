"""M8.7e: bounded base-stage PCM scheduler; explicit event completeness."""
import numpy as np
from voice_m87_event_mask import EventMaskStream, LOOKAHEAD
from voice_m87_transient import TransientStream
from voice_m86_periodicity import PeriodicityStream
from voice_m86_broadband import BroadbandStream
from voice_m87_base_mix import AlignedBaseMixer, frame_policy, FRAME, BLOCK
from voice_m85_incremental_stream import IncrementalStream

# Internal 240-sample grid is independent of caller fragmentation.
FRONT_CAP = LOOKAHEAD + 3*FRAME + BLOCK


def smooth_weight(mask, previous, current, following):
    """Linear transitions below the current permission, never above it."""
    t = np.arange(FRAME, dtype=np.float64)/(FRAME-1)
    envelope = np.minimum(current, np.minimum(previous+(current-previous)*t,
                                      following+(current-following)*(1.-t)))
    return mask*np.maximum(0., envelope)


class BaseStream:
    """Input signed PCM16, output contiguous aligned blocks; no devices.

    advance seals already calibrated event anchors. Fragment invariance
    requires the same completeness at each decision; late data cannot
    revise output. Internal errors require discarding the stream.
    """
    def __init__(self, origin_ns):
        self._mask = EventMaskStream(origin_ns)
        self._transient = TransientStream()
        self._periodic = PeriodicityStream()
        self._broadband = BroadbandStream()
        self._hpss = IncrementalStream('hpss')
        self._mix = AlignedBaseMixer()
        self._pending = np.empty(0,dtype='<i2')
        self._frames = {}
        self._mask_parts = []
        self._waiting = None
        self._previous_gain = 0.
        self.received = self.processed = self.emitted = self.high_water_front = 0
        self.nonzero_weights = 0
        self.closed = False

    def advance(self, watermark, events):
        if self.closed: raise RuntimeError('base stream closed')
        self._mask.advance(watermark,events)

    def _track(self):
        size = len(self._pending)+sum(len(v[0]) for v in self._frames.values())
        if self._waiting is not None: size += FRAME
        self.high_water_front = max(self.high_water_front,size)
        if size>FRONT_CAP: raise RuntimeError('front queue bound violated')

    def _output(self, pairs):
        result=[]
        for a,r in pairs:
            start,pcm=self._mix.consume(a,r)
            if start!=self.emitted: raise RuntimeError('output gap')
            self.emitted+=len(pcm)
            result.append((start,pcm))
        return result

    def _submit(self,start,raw,weight):
        self.nonzero_weights+=int(np.count_nonzero(weight))
        self._mix.push_input(start,raw,weight)
        return self._output(self._hpss.push(raw.astype(np.float64)/32768.))

    def _flush_waiting(self, following):
        if self._waiting is None: return []
        a,raw,mask,gain=self._waiting
        weight=smooth_weight(mask,self._previous_gain,gain,following)
        self._waiting=None
        self._previous_gain=gain
        return self._submit(a,raw,weight)

    def _accept_mask(self, block):
        if block.start%FRAME!=len(self._mask_parts)*48:
            raise RuntimeError('mask frame grid mismatch')
        self._mask_parts.append(block)
        if len(self._mask_parts)!=5: return []
        a=self._mask_parts[0].start
        mask=np.concatenate([b.mask for b in self._mask_parts])
        self._mask_parts.clear()
        raw,pr,br=self._frames.pop(a)
        gain=frame_policy(a+FRAME,pr,br).gain
        out=self._flush_waiting(gain)
        self._waiting=(a,raw,mask,gain)
        return out

    def _tick(self,raw):
        a=self.processed
        x=raw.astype(np.float64)/32768.
        p=self._periodic.push(x); b=self._broadband.push(x)
        if len(p)>1 or len(b)!=1: raise RuntimeError('evidence grid mismatch')
        self._frames[a]=(raw,p[0] if p else None,b[0])
        self.processed+=FRAME
        out=[]
        for r in self._transient.push(x):
            for m in self._mask.push(r): out.extend(self._accept_mask(m))
        return out

    def push(self,raw):
        if self.closed: raise RuntimeError('base stream closed')
        x=np.asarray(raw)
        if (x.ndim!=1 or x.dtype!=np.dtype('<i2') or len(x)>BLOCK
                or np.any(np.abs(x.astype(np.int32))>=.98*32768)):
            raise ValueError('expected safe mono PCM16 block')
        self._pending=np.concatenate((self._pending,x))
        self.received+=len(x)
        self._track()
        out=[]
        while len(self._pending)>=FRAME:
            frame=self._pending[:FRAME].copy()
            self._pending=self._pending[FRAME:].copy()
            out.extend(self._tick(frame))
            self._track()
        return out

    def finish(self):
        if self.closed: raise RuntimeError('base stream closed')
        out=[]
        self._transient.finish(); self._periodic.finish(); self._broadband.finish()
        for m in self._mask.finish(): out.extend(self._accept_mask(m))
        out.extend(self._flush_waiting(0.))
        if len(self._pending):
            out.extend(self._submit(self.processed,self._pending,np.zeros(len(self._pending))))
        self._pending=np.empty(0,dtype='<i2')
        if self.received<self._hpss.window:
            # The startup guard makes all weights zero in this domain.
            if self.nonzero_weights or self.emitted: raise RuntimeError('unexpected short-stream correction')
            while self.emitted<self.received:
                out.extend(self._output([(self.emitted,np.zeros(min(BLOCK,self.received-self.emitted)))]))
            # Discard an unfinished short spectral kernel, no synthetic EOF.
            self._hpss=None
        else:
            out.extend(self._output(self._hpss.finish()))
        self._mix.finish()
        if self._frames or self._mask_parts or self.emitted!=self.received:
            raise RuntimeError('incomplete final join')
        self.closed=True
        return out
