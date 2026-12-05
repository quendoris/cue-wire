"""M8.8d: compact parallel raw-spectrum candidate, NOT equivalent to D."""
import numpy as np
from scipy import fft, signal
from voice_m88_ready import ReadyKernel
from voice_m88_cached import CachedMaskStream
from voice_m87_scheduler import BaseStream, FRAME
from voice_m87_cascade import ATTACK_GAIN, TAIL_GAIN, STRONG_ATTACK_GAIN, STRONG_TAIL_GAIN, SAFE_PCM

SPECS={'hpss':(1024,128,3,11), 'attack':(512,128,3,19), 'tail':(1024,128,4,11)}
REF_CAP=4096
OUTPUT=256


class CompactKernel(ReadyKernel):
    def __init__(self, kind):
        super().__init__(kind)
        self.window,self.hop,self.radius,self.freq_median=SPECS[kind]
        self.context=self.window+self.radius*self.hop
        self.win=signal.get_window('hann',self.window).astype(np.float32)
        self.win2=self.win**2
        self.freq=fft.rfftfreq(self.window,1/48000)
        f=self.freq
        if kind=='hpss':
            self.band=np.clip((f-650)/800,0,1)**2
            self.band*=np.clip((13500-f)/2000,0,1)
        elif kind=='attack':
            self.band=np.clip((f-1000)/1000,0,1)**2
            self.band*=np.clip((14000-f)/2000,0,1)
        else:
            self.band=np.clip((f-900)/950,0,1)**2
            self.band*=np.clip((13000-f)/2000,0,1)


class CompactStream(BaseStream):
    """Parallel references from raw; same event/protection weight as D.

    HPSS base rounding is retained, then Attack/Tail subtract references
    computed from raw rather than from the base PCM. This changes DSP math.
    No audio devices. Caller must discard the instance on internal errors.
    """
    def __init__(self,origin_ns,*,profile='strong'):
        if profile not in ('standard','strong'):
            raise ValueError('unknown profile')
        super().__init__(origin_ns)
        self.profile=profile
        self._mask=CachedMaskStream(origin_ns)
        self._hpss=CompactKernel('hpss')
        self.attack=CompactKernel('attack')
        self.tail=CompactKernel('tail')
        self._kernels={'hpss':self._hpss,'attack':self.attack,'tail':self.tail}
        self._refs={k:{} for k in self._kernels}
        self._spectral_received=0
        self._last_pitch=None
        self.pitch_high=0
        self.high_water=0
        self.residual_changed=self.unsafe_analysis=self.overflow_bypassed=0
        self._attack_gain,self._tail_gain=(
            (STRONG_ATTACK_GAIN,STRONG_TAIL_GAIN) if profile=='strong'
            else (ATTACK_GAIN,TAIL_GAIN))

    @property
    def base(self):
        # Existing offline replay/profiling interface.
        return self

    @property
    def weight_high(self):
        return self._mix.high_water

    def _submit(self,start,raw,weight):
        self.nonzero_weights+=int(np.count_nonzero(weight))
        self._mix.push_input(start,raw,weight)
        return []

    def _guard(self):
        p=self._last_pitch
        return (p.pitch_hz,1.,1.) if p is not None and p.periodic else (0.,0.,1.)

    def _collect(self,kind,pairs):
        q=self._refs[kind]
        for a,r in pairs:
            if a<self.emitted or a in q: raise RuntimeError('duplicate or late reference')
            q[a]=r
        count=sum(len(r) for r in q.values())
        self.high_water=max(self.high_water,count)
        if count>REF_CAP: raise RuntimeError('reference queue bound')

    def _feed_refs(self,start,raw):
        if start!=self._spectral_received: raise RuntimeError('raw spectral gap')
        end=start+len(raw)
        x=raw.astype(np.float64)/32768.
        # Each 240-sample input frame contains only centers whose latest
        # complete 5ms evidence is the row from the previous frame.
        count=(end+127)//128-(start+127)//128
        guards=np.tile(self._guard(),(count,1))
        for kind,k in self._kernels.items():
            self._collect(kind,k.push(x,guards if kind=='tail' else None))
        self._spectral_received=end

    def _join(self):
        out=[]
        while all(self.emitted in q for q in self._refs.values()):
            a=self.emitted
            n=len(self._refs['hpss'][a])
            if a+n>self._mix.received: break
            if not all(len(q[a])==n for q in self._refs.values()):
                raise RuntimeError('reference length mismatch')
            w=self._mix._weight[:n].copy()
            h,r,t=(self._refs[k].pop(a) for k in ('hpss','attack','tail'))
            start,base=self._mix.consume(a,h)
            unsafe=np.abs(base.astype(np.int32))>SAFE_PCM
            self.unsafe_analysis+=int(np.count_nonzero(unsafe))
            w[unsafe]=0.
            y=np.rint(base.astype(float)-32768.*(w*(self._attack_gain*r+self._tail_gain*t)))
            valid=(w>0)&np.isfinite(y)&(y>=-32768)&(y<=32767)
            result=base.copy();result[valid]=y[valid].astype('<i2')
            self.overflow_bypassed+=int(np.count_nonzero((w>0)&~valid))
            self.residual_changed+=int(np.count_nonzero(result!=base))
            if not np.array_equal(result[w==0],base[w==0]):
                raise RuntimeError('off-weight residual changed')
            self.emitted+=n
            out.append((start,result))
        return out

    def _tick(self,raw):
        a=self.processed
        if super()._tick(raw): raise RuntimeError('unexpected parent output')
        self._feed_refs(a,raw)
        self._last_pitch=self._frames[a][1]
        self.pitch_high=max(self.pitch_high,int(self._last_pitch is not None))
        return self._join()

    def finish(self):
        if self.closed: raise RuntimeError('compact stream closed')
        self._transient.finish(); self._periodic.finish(); self._broadband.finish()
        for m in self._mask.finish(): self._accept_mask(m)
        self._flush_waiting(0.)
        if len(self._pending):
            self._submit(self.processed,self._pending,np.zeros(len(self._pending)))
            self._feed_refs(self.processed,self._pending)
        self._pending=np.empty(0,dtype='<i2')
        out=[]
        if self.received<1024:
            if self.nonzero_weights or self.emitted:
                raise RuntimeError('unexpected short-stream correction')
            while self.emitted<self.received:
                n=min(OUTPUT,self.received-self.emitted)
                out.append(self._mix.consume(self.emitted,np.zeros(n)))
                self.emitted+=n
            for q in self._refs.values(): q.clear()
            self._kernels.clear()
            self._hpss=self.attack=self.tail=None
        else:
            for kind,k in self._kernels.items():
                self._collect(kind,k.finish(np.asarray([self._guard()]) if kind=='tail' else None))
            out.extend(self._join())
        self._mix.finish()
        self._last_pitch=None
        if self._frames or self._mask_parts or any(self._refs.values()) or self.emitted!=self.received:
            raise RuntimeError('incomplete compact join')
        self.closed=True
        return out
