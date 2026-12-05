"""M8.6b: causal nonperiodic acoustic evidence; never a speech classifier."""
from typing import NamedTuple
import numpy as np

RATE = 48000
FRAME = 240
BLOCK = 512
RUN = 4
HOLD = 3840


class Evidence(NamedTuple):
    end_sample: int
    difference_rms: float
    difference_crest: float
    occupied_fraction: float
    distributed: bool
    sustained: bool
    held: bool


class BroadbandStream:
    """Fixed 5 ms grid; first difference is a high-frequency proxy, not HPSS.

    Negative evidence does not authorize suppression. Positive evidence
    can also arise from mechanical noise or tones. No audio modification.
    """
    def __init__(self):
        self._pending = np.empty(0, dtype=np.float64)
        self._previous = 0.
        self.received = self.frames = self.run = self.high_water = 0
        self._hold_until = 0
        self.closed = False

    def _measure(self, x):
        d = np.diff(x, prepend=self._previous)
        rms = float(np.sqrt(np.mean(d*d)))
        crest = float(np.max(np.abs(d))/rms) if rms else 0.
        occupied = float(np.count_nonzero(np.abs(d) >= .005)/FRAME)
        distributed = rms >= .003 and crest <= 6. and occupied >= .25
        self.run = min(RUN, self.run+1) if distributed else 0
        sustained = self.run == RUN
        self.frames += 1
        end = self.frames*FRAME
        if sustained:
            self._hold_until = end+HOLD
        self._previous = float(x[-1])
        return Evidence(end, rms, crest, occupied, distributed, sustained,
                        sustained or end < self._hold_until)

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
        out = []
        count = len(self._pending)//FRAME
        for i in range(count):
            out.append(self._measure(self._pending[i*FRAME:(i+1)*FRAME]))
        self._pending = self._pending[count*FRAME:].copy()
        return out

    def finish(self):
        if self.closed:
            raise RuntimeError('stream finished')
        # Incomplete trailing frame is unknown, not padded or backdated.
        self.closed = True
        self._pending = np.empty(0, dtype=np.float64)
        self._previous = 0.
        self.run = self._hold_until = 0
        return []
