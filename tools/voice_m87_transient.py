"""M8.7b: causal highband acoustic transient evidence, no audio correction."""
from collections import deque
from typing import NamedTuple
import numpy as np
from scipy import signal

RATE = 48000
FRAME = 48
BLOCK = 512
HISTORY = 93
BASE_COUNT = 62
MIN_RMS = .0005
RELATIVE = 4.
FLOOR = 1e-9


class Evidence(NamedTuple):
    end_sample: int
    rms: float
    background: float | None
    threshold: float | None
    transient: bool | None


class TransientStream:
    """1 ms causal RMS on 1300–9000 Hz SOS-filtered samples.

    For frame k, background is the median of frame k-93 through k-32
    inclusive. The recent 31 frames are excluded. None means unready;
    positive evidence is not proof of a keyboard click or speech absence.
    """
    def __init__(self):
        self._sos = signal.butter(4, (1300, 9000), btype='bandpass', fs=RATE, output='sos')
        self._state = np.zeros((len(self._sos), 2), np.float64)
        self._pending = np.empty(0, np.float64)
        self._history = deque(maxlen=HISTORY)
        self.received = self.frames = self.high_water = 0
        self.closed = False

    def _frame(self, x):
        y, self._state = signal.sosfilt(self._sos, x, zi=self._state)
        rms = float(np.sqrt(np.mean(y*y)))
        background = threshold = transient = None
        if len(self._history) == HISTORY:
            background = float(np.median(list(self._history)[:BASE_COUNT]))
            threshold = max(MIN_RMS, RELATIVE*max(background, FLOOR))
            transient = rms >= threshold
        self._history.append(rms)
        self.frames += 1
        return Evidence(self.frames*FRAME, rms, background, threshold, transient)

    def push(self, samples):
        if self.closed:
            raise RuntimeError('stream finished')
        x = np.asarray(samples)
        if x.ndim != 1 or len(x)>BLOCK or x.dtype.kind not in 'fiu':
            raise ValueError('expected normalized mono block')
        x = x.astype(np.float64)
        if not np.all(np.isfinite(x)) or np.any(np.abs(x)>1):
            raise ValueError('invalid normalized audio')
        self._pending = np.concatenate((self._pending, x))
        self.received += len(x)
        self.high_water = max(self.high_water, len(self._pending))
        count = len(self._pending)//FRAME
        rows = [self._frame(self._pending[i*FRAME:(i+1)*FRAME]) for i in range(count)]
        self._pending = self._pending[count*FRAME:].copy()
        return rows

    def finish(self):
        if self.closed:
            raise RuntimeError('stream finished')
        self.closed = True
        self._pending = np.empty(0, np.float64)
        self._history.clear()
        self._state.fill(0)
        return []
