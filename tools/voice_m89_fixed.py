"""M8.9c: fixed single-frame STFT specialization, opt-in exact E candidate."""
import numpy as np
from scipy import fft, ndimage, signal
from voice_m89_shared import SharedCompactStream, SharedHPSS
from voice_m88_compact import CompactKernel


class FixedSTFT:
    """Specialize the frozen SciPy padded=True single-frame STFT.

    Keep its float32 input, complex64 Hann coefficient quantization,
    float64 padded-path multiplication, complex64 scale and final
    complex64 cast. Do not substitute a float32 FFT or change scaling.
    """
    def __init__(self,window):
        self.window=window
        self.win=signal.get_window('hann',window).astype(np.complex64)
        self.scale=np.sqrt(1.0/self.win.sum()**2)
        self.win.setflags(write=False)
        # Fail closed if the installed SciPy does not match the specialization
        # on the deterministic startup probe. This is not an exhaustive proof.
        rng=np.random.default_rng(20261205)
        for frame in (np.zeros(window,np.float32),rng.normal(0,.05,window).astype(np.float32)):
            expected=signal.stft(frame,fs=48000,window='hann',nperseg=window,
                noverlap=window-128,boundary=None,padded=True)[2][:,0]
            actual=self.transform(frame)
            if expected.dtype!=actual.dtype or not np.array_equal(expected.view(np.uint32),actual.view(np.uint32)):
                raise RuntimeError('installed SciPy STFT differs from fixed specialization')

    def transform(self,frame):
        z=fft.rfft((self.win*frame.astype(np.float64)).real)
        z*=self.scale
        return z.astype(np.complex64)


class FixedAnalysisMixin:
    def _init_fixed(self):
        self.fixed=FixedSTFT(self.window)

    def _analyse(self,j):
        left=j*self.hop-self.window//2
        a,b=max(0,left),min(self.received,left+self.window)
        frame=np.zeros(self.window,np.float32)
        if b>a:
            if a<self._origin: raise RuntimeError('analysis input history gap')
            frame[a-left:b-left]=self._samples[a-self._origin:b-self._origin]
        z=self.fixed.transform(frame)
        amp=np.abs(z)
        perc=ndimage.median_filter(amp,size=self.freq_median,mode='reflect')
        self._frames[j]=(z,amp,perc)
        self.analysis_frames+=1
        self.high_water_frames=max(self.high_water_frames,len(self._frames))
        keep=min(self.received,max(0,self.analysis_frames*self.hop-self.window//2))
        self._samples=self._samples[keep-self._origin:].copy()
        self._origin=keep


class FixedHPSS(FixedAnalysisMixin,SharedHPSS):
    def __init__(self,shared):
        super().__init__(shared)
        self._init_fixed()

    def _analyse(self,j):
        super()._analyse(j)
        self.shared.put(j,self._frames[j])


class FixedAttack(FixedAnalysisMixin,CompactKernel):
    def __init__(self):
        super().__init__('attack')
        self._init_fixed()


class FixedCompactStream(SharedCompactStream):
    """Only the two remaining STFT producers are specialized."""
    def __init__(self,origin_ns,*,profile='strong'):
        super().__init__(origin_ns,profile=profile)
        self._hpss=FixedHPSS(self.shared)
        self.attack=FixedAttack()
        self._kernels={'hpss':self._hpss,'attack':self.attack,'tail':self.tail}
