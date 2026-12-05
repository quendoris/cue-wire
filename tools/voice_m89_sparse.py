"""M8.9d: exact on-demand spectral tiles for finalized compact E weights."""
import numpy as np
from scipy import fft, ndimage
from voice_m88_compact import CompactKernel
from voice_m89_fixed import FixedSTFT
from voice_m87_scheduler import BaseStream
from voice_m88_cached import CachedMaskStream
from voice_m87_cascade import ATTACK_GAIN, TAIL_GAIN, STRONG_ATTACK_GAIN, STRONG_TAIL_GAIN, SAFE_PCM

TILE = 256
HOP = 128
FUTURE = 1408
HISTORY = 1536
RAW_CAP = 4096
CACHE_CAP = 64


class SparseSpectrum:
    """Absolute-frame caches; calculate only frames affecting requested tiles."""
    def __init__(self):
        self.spec = {k: CompactKernel(k) for k in ('hpss','attack','tail')}
        self.fixed = {n: FixedSTFT(n) for n in (512,1024)}
        self.raw = np.empty(0,np.float32)
        self.origin = self.received = 0
        self.pitch = {}
        self.analysis = {}
        self.synthesis = {}
        self.analysis_count = self.synthesis_count = 0
        self.raw_peak = self.cache_peak = self.pitch_peak = 0

    def push(self,start,pcm,pitch=None):
        if start != self.received:
            raise RuntimeError('sparse raw gap')
        self.raw = np.concatenate((self.raw,pcm.astype(np.float32)/32768.))
        self.received += len(pcm)
        if pitch is not None:
            self.pitch[pitch.end_sample] = pitch
            self.pitch_peak=max(self.pitch_peak,len(self.pitch))
        self.raw_peak = max(self.raw_peak,len(self.raw))
        if len(self.raw)>RAW_CAP:
            raise RuntimeError('sparse raw capacity')

    def _track(self):
        self.cache_peak=max(self.cache_peak,len(self.analysis)+len(self.synthesis))
        if self.cache_peak>CACHE_CAP:
            raise RuntimeError('sparse cache capacity')

    def _analysis(self,k,j):
        N=k.window
        key=(N,j)
        if key not in self.analysis:
            left=j*HOP-N//2
            a,b=max(0,left),min(self.received,left+N)
            frame=np.zeros(N,np.float32)
            if b>a:
                if a<self.origin:raise RuntimeError('missing sparse raw history')
                frame[a-left:b-left]=self.raw[a-self.origin:b-self.origin]
            z=self.fixed[N].transform(frame)
            amp=np.abs(z)
            perc=ndimage.median_filter(amp,size=k.freq_median,mode='reflect')
            self.analysis[key]=(z,amp,perc)
            self.analysis_count+=1;self._track()
        return self.analysis[key]

    def _synth(self,k,j,total):
        key=(k.kind,j)
        if key not in self.synthesis:
            z,_,perc=self._analysis(k,j)
            amp=np.stack([self._analysis(k,k._reflect(i,total))[1]
                for i in range(j-k.radius,j+k.radius+1)],axis=1)
            harmonic=np.median(amp,axis=1)
            if k.kind=='hpss':
                pe=perc*perc;he=harmonic*harmonic
                ratio=pe/(pe+he+1e-13)
            else:
                ratio=perc**2/(perc**2+harmonic**2+1e-13)
            if k.kind in ('hpss','attack'):
                soft=ratio*k.band
            else:
                p=self.pitch.get(min(j*HOP,self.received)//240*240)
                f=k.freq
                if p is not None and p.periodic:
                    hz=p.pitch_hz
                    safe=1.-np.exp(-.5*(np.abs(f-np.rint(f/hz)*hz)/35.)**2)
                else:
                    safe=np.where(f<4200,0.,1.)
                soft=(.35+.30*ratio)*safe*k.band
            frame=fft.irfft(z*soft.astype(np.float32)+0j,n=k.window)
            frame*=k.win.sum();frame*=k.win
            self.synthesis[key]=frame
            self.synthesis_count+=1;self._track()
        return self.synthesis[key]

    def tile(self,a,n,*,eof=False):
        b=a+n
        if a<0 or a%TILE or not 0<n<=TILE or b>self.received or (not eof and (n!=TILE or self.received<b+FUTURE)):
            raise RuntimeError('unready spectral tile')
        total=(self.received+HOP-1)//HOP+1 if eof else self.received//HOP+1
        out=[]
        for k in self.spec.values():
            N=k.window
            lo=max(0,(a-N//2)//HOP+1)
            hi=min(total-1,(b-1+N//2)//HOP)
            acc=np.zeros(n,np.float32);norm=np.zeros(n,np.float32)
            for j in range(lo,hi+1):
                left=j*HOP-N//2
                u,v=max(a,left),min(b,left+N)
                frame=self._synth(k,j,total)
                acc[u-a:v-a]+=frame[u-left:v-left]
                norm[u-a:v-a]+=k.win2[u-left:v-left]
            out.append((acc/np.where(norm>1e-10,norm,1.0)).astype(np.float64))
        return tuple(out)

    def discard(self,a):
        keep=max(0,a-HISTORY)
        if keep<self.origin or keep>self.received:raise RuntimeError('invalid sparse retention')
        self.raw=self.raw[keep-self.origin:].copy();self.origin=keep
        self.pitch={j:p for j,p in self.pitch.items() if j>=max(0,a-1024)}
        self.analysis={key:v for key,v in self.analysis.items() if key[1]*HOP>=a-1024}
        self.synthesis={key:v for key,v in self.synthesis.items() if key[1]*HOP+ self.spec[key[0]].window//2>a}

    def clear(self):
        self.raw=np.empty(0,np.float32);self.pitch.clear();self.analysis.clear();self.synthesis.clear()


class SparseCompactStream(BaseStream):
    """Same finalized weights and two PCM rounding stages as E."""
    def __init__(self,origin_ns,*,profile='strong'):
        if profile not in ('standard','strong'):raise ValueError('unknown profile')
        super().__init__(origin_ns)
        self._hpss=None
        self._mask=CachedMaskStream(origin_ns)
        self.spectrum=SparseSpectrum()
        self._attack_gain,self._tail_gain=((STRONG_ATTACK_GAIN,STRONG_TAIL_GAIN)
            if profile=='strong' else (ATTACK_GAIN,TAIL_GAIN))
        self.residual_changed=self.unsafe_analysis=self.overflow_bypassed=0
        self.dry_tiles=self.active_tiles=0

    @property
    def base(self):return self
    @property
    def high_water(self):return self.spectrum.raw_peak
    @property
    def weight_high(self):return self._mix.high_water
    @property
    def pitch_high(self):return self.spectrum.pitch_peak

    def _submit(self,start,raw,weight):
        self.nonzero_weights+=int(np.count_nonzero(weight))
        self._mix.push_input(start,raw,weight)
        return []

    def _join(self,eof=False):
        out=[]
        while self.emitted<self._mix.received:
            a=self.emitted
            n=min(TILE,self._mix.received-a)
            if not eof and (n<TILE or self.spectrum.received<a+n+FUTURE):break
            w=self._mix._weight[:n].copy()
            if not np.any(w):
                self.dry_tiles+=1
                start,result=self._mix.consume(a,np.zeros(n))
            else:
                self.active_tiles+=1
                h,r,t=self.spectrum.tile(a,n,eof=eof)
                start,base=self._mix.consume(a,h)
                unsafe=np.abs(base.astype(np.int32))>SAFE_PCM
                self.unsafe_analysis+=int(np.count_nonzero(unsafe));w[unsafe]=0.
                y=np.rint(base.astype(float)-32768.*(w*(self._attack_gain*r+self._tail_gain*t)))
                ok=(w>0)&np.isfinite(y)&(y>=-32768)&(y<=32767)
                result=base.copy();result[ok]=y[ok].astype('<i2')
                self.overflow_bypassed+=int(np.count_nonzero((w>0)&~ok))
                self.residual_changed+=int(np.count_nonzero(result!=base))
            self.emitted+=n;out.append((start,result))
            self.spectrum.discard(self.emitted)
        return out

    def _tick(self,raw):
        a=self.processed
        if super()._tick(raw):raise RuntimeError('unexpected parent output')
        self.spectrum.push(a,raw,self._frames[a][1])
        return self._join()

    def finish(self):
        if self.closed:raise RuntimeError('sparse stream closed')
        self._transient.finish();self._periodic.finish();self._broadband.finish()
        for m in self._mask.finish():self._accept_mask(m)
        self._flush_waiting(0.)
        if len(self._pending):
            self._submit(self.processed,self._pending,np.zeros(len(self._pending)))
            self.spectrum.push(self.processed,self._pending)
        self._pending=np.empty(0,dtype='<i2')
        out=self._join(eof=True)
        self._mix.finish();self.spectrum.clear()
        if self._frames or self._mask_parts or self.emitted!=self.received:
            raise RuntimeError('incomplete sparse join')
        self.closed=True
        return out
