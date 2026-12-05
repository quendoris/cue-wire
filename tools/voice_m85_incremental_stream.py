"""M8.5c: incremental finite spectral kernels; offline numerical experiment."""
from __future__ import annotations
import numpy as np
from scipy import fft, ndimage, signal
from voice_m85_tail_stream import _guards

RATE = 48000
BLOCK = 512


class IncrementalStream:
    """Each STFT, median mask and inverse frame is evaluated once.

    Attack and C006 HPSS need no guards; tail uses the M8.5b contract.
    Output schedule and finite endpoints match the bounded references.
    """
    def __init__(self, kind):
        if kind not in ('attack', 'tail', 'hpss'):
            raise ValueError('unknown spectral kernel')
        self.kind = kind
        self.window, self.hop, self.radius, self.freq_median = (
            (512, 128, 12, 19) if kind == 'attack' else
            (2048, 256, 9 if kind == 'hpss' else 13, 21))
        self.context = self.window + self.radius*self.hop
        self.win = signal.get_window('hann', self.window).astype(np.float32)
        self.win2 = self.win**2
        self.freq = fft.rfftfreq(self.window, 1/RATE)
        f = self.freq
        self.band = (np.clip((f-1000)/1000, 0, 1)**2 if kind == 'attack'
                     else np.clip((f-900)/950, 0, 1)**2)
        self.band *= np.clip(((14000 if kind == 'attack' else 13000)-f)/2000, 0, 1)
        if kind == 'hpss':
            self.band = np.clip((f-650)/800, 0, 1)**2
            self.band *= np.clip((13500-f)/2000, 0, 1)
        self._samples = np.empty(0, np.float32)
        self._origin = 0
        self._frames = {}
        self._guards = {}
        self._acc = np.empty(0, np.float32)
        self._norm = np.empty(0, np.float32)
        self.received = self.emitted = self.analysis_frames = self.synthesis_frames = 0
        self.high_water_samples = self.high_water_frames = self.high_water_output = self.high_water_guards = 0
        self.closed = False

    def _ceil(self, n):
        return (n+self.hop-1)//self.hop

    def _analyse(self, j):
        left = j*self.hop-self.window//2
        a, b = max(0, left), min(self.received, left+self.window)
        frame = np.zeros(self.window, np.float32)
        if b > a:
            assert a >= self._origin
            frame[a-left:b-left] = self._samples[a-self._origin:b-self._origin]
        # A single complete window uses the same scaling and FFT as the frozen STFT.
        # Keep padded=True: SciPy's padding path also affects arithmetic dtype.
        _, _, z = signal.stft(frame, fs=RATE, window='hann', nperseg=self.window,
                              noverlap=self.window-self.hop, boundary=None, padded=True)
        z = z[:, 0].copy()
        amp = np.abs(z)
        perc = ndimage.median_filter(amp, size=self.freq_median, mode='reflect')
        self._frames[j] = (z, amp, perc)
        self.analysis_frames += 1
        self.high_water_frames = max(self.high_water_frames, len(self._frames))
        keep = min(self.received, max(0, self.analysis_frames*self.hop-self.window//2))
        self._samples = self._samples[keep-self._origin:].copy()
        self._origin = keep

    @staticmethod
    def _reflect(i, n):
        i %= 2*n
        return i if i < n else 2*n-1-i

    def _synth(self, j, n):
        z, _, perc = self._frames[j]
        amp = np.stack([self._frames[self._reflect(i, n)][1]
                        for i in range(j-self.radius, j+self.radius+1)], axis=1)
        harmonic = np.median(amp, axis=1)
        if self.kind == 'hpss':
            # Preserve C006 multiplication and denominator evaluation order.
            perc_energy = perc*perc
            harm_energy = harmonic*harmonic
            ratio = perc_energy/(perc_energy+harm_energy+1e-13)
        else:
            ratio = perc**2/(perc**2+harmonic**2+1e-13)
        if self.kind in ('attack', 'hpss'):
            soft = ratio*self.band
        else:
            pitch, confidence, voice = self._guards.pop(j)
            if voice and confidence:
                f = self.freq
                safe = 1.-np.exp(-.5*(np.abs(f-np.rint(f/pitch)*pitch)/35.)**2)
            elif voice:
                safe = np.where(self.freq < 4200, 0., 1.)
            else:
                safe = np.ones_like(self.freq)
            soft = (.35+.30*ratio)*safe*self.band
        frame = fft.irfft(z*soft.astype(np.float32)+0j, n=self.window)
        frame *= self.win.sum()
        frame *= self.win
        left = j*self.hop-self.window//2
        a = max(0, left)
        b = left+self.window
        assert a >= self.emitted
        need = b-self.emitted-len(self._acc)
        if need > 0:
            self._acc = np.pad(self._acc, (0, need))
            self._norm = np.pad(self._norm, (0, need))
        self._acc[a-self.emitted:b-self.emitted] += frame[a-left:]
        self._norm[a-self.emitted:b-self.emitted] += self.win2[a-left:]
        self.synthesis_frames += 1
        self.high_water_output = max(self.high_water_output, len(self._acc))
        # Keep the last radius frames for the next median; right reflection
        # at EOF can only access these or newer frames.
        keep = max(0, self.synthesis_frames-self.radius)
        for k in tuple(self._frames):
            if k < keep:
                del self._frames[k]

    def _drain(self, eof=False):
        total = self._ceil(self.received)+1 if eof else None
        output = []
        while (self.analysis_frames < total if eof else
               self.analysis_frames*self.hop+self.window//2 <= self.received):
            self._analyse(self.analysis_frames)
            while self.synthesis_frames+self.radius < self.analysis_frames:
                self._synth(self.synthesis_frames, self.analysis_frames)
        if eof:
            while self.synthesis_frames < total:
                self._synth(self.synthesis_frames, total)
        while self.emitted < self.received and (eof or self.received-self.emitted >= BLOCK+self.context):
            count = min(BLOCK, self.received-self.emitted)
            assert eof or self.synthesis_frames*self.hop-self.window//2 >= self.emitted+count
            y = self._acc[:count]/np.where(self._norm[:count]>1e-10, self._norm[:count], 1.0)
            output.append((self.emitted, y.astype(np.float64)))
            self._acc = self._acc[count:].copy()
            self._norm = self._norm[count:].copy()
            self.emitted += count
        return output

    def push(self, samples, guards=None):
        if self.closed:
            raise RuntimeError('stream already finished')
        x = np.asarray(samples)
        if (x.ndim != 1 or len(x)>BLOCK or x.dtype.kind not in 'fiu'
                or not np.all(np.isfinite(x)) or np.any(np.abs(x.astype(np.float64))>=.98)):
            raise ValueError('invalid input block')
        x = x.astype(np.float32)
        if np.any(np.abs(x)>=.98):
            raise ValueError('rounded input out of range')
        end = self.received+len(x)
        if self.kind == 'tail':
            first = self._ceil(self.received)
            g = _guards(guards, self._ceil(end)-first)
            self._guards.update((first+i, row.copy()) for i,row in enumerate(g))
        elif guards is not None:
            raise ValueError('this kernel has no guards')
        self.high_water_guards = max(self.high_water_guards, len(self._guards))
        self._samples = np.concatenate((self._samples, x))
        self.high_water_samples = max(self.high_water_samples, len(self._samples))
        self.received = end
        return self._drain()

    def finish(self, terminal_guard=None):
        if self.closed:
            raise RuntimeError('stream already finished')
        if self.received < self.window:
            raise ValueError('stream shorter than one window')
        if self.kind == 'tail':
            self._guards[self._ceil(self.received)] = _guards(terminal_guard, 1)[0].copy()
            self.high_water_guards = max(self.high_water_guards, len(self._guards))
        elif terminal_guard is not None:
            raise ValueError('this kernel has no guards')
        output = self._drain(eof=True)
        self._samples = self._acc = self._norm = np.empty(0, np.float32)
        self._frames.clear()
        assert not self._guards
        self.closed = True
        return output
