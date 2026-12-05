"""M8.7f: bounded residual cascade on the accepted base scheduler."""
import numpy as np
from voice_m87_scheduler import BaseStream, FRAME, BLOCK
from voice_m85_incremental_stream import IncrementalStream

ATTACK_GAIN = .75
TAIL_GAIN = .50
STRONG_ATTACK_GAIN = 1.125
STRONG_TAIL_GAIN = .75
TAP_CAP = 8192
RESIDUAL_CAP = 6400
SAFE_PCM = 32112


def analysis_input(pcm, weight):
    unsafe=np.abs(pcm.astype(np.int32))>SAFE_PCM
    w=weight.copy(); w[unsafe]=0.
    x=np.clip(pcm,-SAFE_PCM,SAFE_PCM).astype(float)/32768.
    return x,w,int(np.count_nonzero(unsafe))


class _BaseTap(BaseStream):
    """Retain finalized base weights and original pitch rows until joined."""
    def __init__(self, origin_ns):
        super().__init__(origin_ns)
        self.weights = np.empty(0, np.float64)
        self.pitch = {}
        self.weight_cursor = 0
        self.weight_high = self.pitch_high = 0

    def _tick(self, raw):
        a = self.processed
        out = super()._tick(raw)
        _, pr, _ = self._frames[a]
        if pr is not None:
            self.pitch[pr.end_sample] = pr
        self.pitch_high = max(self.pitch_high, len(self.pitch))
        if len(self.pitch)>64: raise RuntimeError('pitch queue bound')
        return out

    def _submit(self, start, raw, weight):
        if start != self.weight_cursor+len(self.weights):
            raise RuntimeError('weight tap gap')
        self.weights = np.concatenate((self.weights,weight))
        self.weight_high = max(self.weight_high,len(self.weights))
        if len(self.weights)>TAP_CAP: raise RuntimeError('weight tap bound')
        return super()._submit(start,raw,weight)

    def take(self, start, n):
        if start!=self.weight_cursor or len(self.weights)<n:
            raise RuntimeError('weight join gap')
        w=self.weights[:n].copy()
        self.weights=self.weights[n:].copy()
        self.weight_cursor+=n
        return w

    def guard(self, center):
        end=min(center,self.processed)//FRAME*FRAME
        p=self.pitch.get(end)
        return (p.pitch_hz,1.,1.) if p is not None and p.periodic else (0.,0.,1.)


class CascadeStream:
    """Base -> parallel Attack/Tail -> bounded aligned residual PCM mixer.

    Same event/protection support as base; no new suppression permission.
    Caller supplies calibrated anchors and completeness via advance.
    Internal error requires discarding instance. No device access.
    """
    def __init__(self, origin_ns, *, profile="standard"):
        if profile not in ("standard", "strong"):
            raise ValueError("unknown cascade profile")
        self.profile = profile
        self._attack_gain, self._tail_gain = ((ATTACK_GAIN, TAIL_GAIN) if profile == "standard"
                                               else (STRONG_ATTACK_GAIN, STRONG_TAIL_GAIN))
        self.base=_BaseTap(origin_ns)
        self.attack=IncrementalStream('attack')
        self.tail=IncrementalStream('tail')
        self._queue={}
        self._attacks={}
        self.fed=self.emitted=self.high_water=0
        self.residual_changed=self.unsafe_analysis=self.overflow_bypassed=0
        self.closed=False

    def advance(self, watermark, events):
        if self.closed: raise RuntimeError('cascade closed')
        self.base.advance(watermark,events)

    def _collect_attack(self, pairs):
        for a,r in pairs:
            if a not in self._queue or a in self._attacks:
                raise RuntimeError('attack join mismatch')
            self._attacks[a]=r

    def _mix(self, pairs):
        out=[]
        for a,t in pairs:
            if a!=self.emitted or a not in self._queue or a not in self._attacks:
                raise RuntimeError('tail join mismatch')
            pcm,w=self._queue.pop(a); r=self._attacks.pop(a)
            if r.shape!=pcm.shape or t.shape!=pcm.shape:
                raise RuntimeError('residual length mismatch')
            y=np.rint(pcm.astype(float)-32768.*(w*(self._attack_gain*r+self._tail_gain*t)))
            ok=(w>0)&np.isfinite(y)&(y>=-32768)&(y<=32767)
            result=pcm.copy(); result[ok]=y[ok].astype('<i2')
            self.overflow_bypassed+=int(np.count_nonzero((w>0)&~ok))
            self.residual_changed+=int(np.count_nonzero(result!=pcm))
            if not np.array_equal(result[w==0],pcm[w==0]):
                raise RuntimeError('dry residual PCM changed')
            self.emitted+=len(pcm); out.append((a,result))
        return out

    def _feed(self, pairs):
        out=[]
        for a,pcm in pairs:
            if a!=self.fed: raise RuntimeError('base join gap')
            w=self.base.take(a,len(pcm))
            # Limit only the analysis surrogate; audible PCM stays unchanged
            # at unsafe samples, including those produced by the base mixer.
            x,w,unsafe=analysis_input(pcm,w)
            self.unsafe_analysis+=unsafe
            end=a+len(pcm)
            g=np.asarray([self.base.guard(j*256) for j in range((a+255)//256,(end+255)//256)],float).reshape(-1,3)
            self._queue[a]=(pcm,w); self.fed=end
            self.high_water=max(self.high_water,self.fed-self.emitted)
            if self.fed-self.emitted>RESIDUAL_CAP: raise RuntimeError('residual queue bound')
            self._collect_attack(self.attack.push(x))
            out.extend(self._mix(self.tail.push(x,g)))
            keep=end//FRAME*FRAME
            self.base.pitch={k:v for k,v in self.base.pitch.items() if k>=keep}
        return out

    def push(self, raw):
        if self.closed: raise RuntimeError('cascade closed')
        return self._feed(self.base.push(raw))

    def finish(self):
        if self.closed: raise RuntimeError('cascade closed')
        out=self._feed(self.base.finish())
        if self.fed<2048:
            for a,(pcm,w) in sorted(self._queue.items()):
                if np.any(w) or a!=self.emitted: raise RuntimeError('unexpected short residual')
                out.append((a,pcm)); self.emitted+=len(pcm)
            self._queue.clear(); self._attacks.clear()
            self.attack=self.tail=None
        else:
            self._collect_attack(self.attack.finish())
            g=np.asarray([self.base.guard(((self.fed+255)//256)*256)])
            out.extend(self._mix(self.tail.finish(g)))
        self.base.pitch.clear()
        if self._queue or self._attacks or len(self.base.weights) or self.emitted!=self.base.received:
            raise RuntimeError('incomplete cascade join')
        self.closed=True
        return out
