"""M8.6a: causal periodicity evidence, not a speech detector or mixer."""
from collections import deque
from typing import NamedTuple
import numpy as np
from scipy import signal

RATE = 48000
DECIMATION = 24
FRAME = 100
HOP = 10
BLOCK = 512
HOLD = 5760  # 120 ms, experimental; not fitted to physical data
LAGS = range(7, 23)


class Evidence(NamedTuple):
    end_sample: int  # exclusive input watermark, not acoustic center
    pitch_hz: float
    correlation: float
    energy: float
    periodic: bool
    held: bool


class PeriodicityStream:
    """Causal SOS with zero initial state and globally phased decimation.

    Missing/negative periodicity is UNKNOWN, never proof of no speech.
    No backdating, EOF padding, hardware, event data or correction.
    """
    def __init__(self):
        self._sos = signal.butter(4, (90, 470), btype='bandpass', fs=RATE, output='sos')
        self._state = np.zeros((len(self._sos), 2), np.float64)
        self._history = deque(maxlen=FRAME)
        self._window = np.hanning(FRAME)
        self.received = self.decimated = self.frames = 0
        self._hold_until = 0
        self.closed = False

    def _evidence(self, end):
        x = np.asarray(self._history, dtype=np.float64)
        w = (x-x.mean())*self._window
        energy = float(np.sqrt(np.mean(w*w)))
        scores = []
        for lag in LAGS:
            a, b = w[:-lag], w[lag:]
            scores.append(float(np.sum(a*b)/np.sqrt(np.sum(a*a)*np.sum(b*b)+1e-24)))
        best = int(np.argmax(scores))
        correlation = scores[best]
        periodic = correlation > .66 and energy > .001
        if periodic:
            self._hold_until = end+HOLD
        self.frames += 1
        return Evidence(end, 2000./LAGS[best] if periodic else 0., correlation,
                        energy, periodic, periodic or end < self._hold_until)

    def push(self, samples):
        if self.closed:
            raise RuntimeError('stream finished')
        x = np.asarray(samples)
        if x.ndim != 1 or len(x)>BLOCK or x.dtype.kind not in 'fiu':
            raise ValueError('expected normalized mono block')
        x = x.astype(np.float64)
        if not np.all(np.isfinite(x)) or np.any(np.abs(x)>1):
            raise ValueError('invalid normalized audio')
        if not len(x):
            return []
        y, state = signal.sosfilt(self._sos, x, zi=self._state)
        if not np.all(np.isfinite(y)) or not np.all(np.isfinite(state)):
            raise RuntimeError('nonfinite filter state')
        out = []
        # Keep the last sample of each complete 24-sample group.
        for i in range((DECIMATION-1-self.received)%DECIMATION, len(y), DECIMATION):
            self._history.append(float(y[i]))
            self.decimated += 1
            if self.decimated >= FRAME and (self.decimated-FRAME)%HOP == 0:
                out.append(self._evidence(self.received+i+1))
        self._state = state
        self.received += len(x)
        return out

    def finish(self):
        if self.closed:
            raise RuntimeError('stream finished')
        self.closed = True
        self._history.clear()
        self._state.fill(0)
        self._hold_until = 0
        return []
