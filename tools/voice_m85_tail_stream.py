"""M8.5b: finite long-tail reference, conditional on external frame guards.
No pitch estimation, devices, audio routing or real-time deadline claim.
"""
from __future__ import annotations
import numpy as np
from scipy import signal, ndimage

RATE = 48000
WINDOW = 2048
HOP = 256
BLOCK = 512
CONTEXT = WINDOW + 13 * HOP
MAX_BUFFER = 2 * CONTEXT + 2 * BLOCK


def _ceil_frames(n):
    return (n + HOP - 1) // HOP


def _guards(rows, count):
    g = np.asarray(rows)
    if (g.shape != (count, 3) or g.dtype.kind not in 'fbiu'
            or not np.all(np.isfinite(g))):
        raise ValueError('expected frame rows (pitch_hz, confident, recognized_voice)')
    g = g.astype(np.float64)
    if (np.any(g[:, 0] < 0) or np.any(~np.isin(g[:, 1:], (0, 1)))
            or np.any((g[:, 1] == 1) & ((g[:, 0] < 1) | (g[:, 0] > RATE/2)))):
        raise ValueError('invalid frame guard')
    return g


def long_reference(samples, guards):
    """Frozen spectral math with pitch/voice decisions provided on its grid."""
    x = np.asarray(samples)
    if (x.ndim != 1 or len(x) < WINDOW or x.dtype.kind not in 'fiu'
            or not np.all(np.isfinite(x)) or np.any(np.abs(x.astype(np.float64)) >= .98)):
        raise ValueError('invalid mono input')
    x = x.astype(np.float32)
    if np.any(np.abs(x) >= .98):
        raise ValueError('rounded sample outside M6 input contract')
    g = _guards(guards, _ceil_frames(len(x)) + 1)
    f, _, spectrum = signal.stft(x, fs=RATE, window='hann', nperseg=WINDOW,
        noverlap=WINDOW-HOP, boundary='zeros', padded=True)
    amp = np.abs(spectrum)
    harmonic = ndimage.median_filter(amp, size=(1, 27), mode='reflect')
    percussive = ndimage.median_filter(amp, size=(21, 1), mode='reflect')
    ratio = percussive**2 / (percussive**2 + harmonic**2 + 1e-13)
    confident = g[:, 1].astype(bool)
    recognized = g[:, 2].astype(bool)
    safe_pitch = np.where(confident, np.maximum(g[:, 0], 1.), 200.)
    grid = f[:, None]
    separation = np.abs(grid - np.rint(grid/safe_pitch[None, :])*safe_pitch[None, :])
    interharmonic = 1. - np.exp(-.5*(separation/35.)**2)
    interharmonic = np.where((recognized & confident)[None, :], interharmonic, 1.)
    safe_bins = np.where((grid < 4200) & (recognized & ~confident)[None, :], 0., interharmonic)
    band = np.clip((f-900)/950, 0, 1)**2
    band *= np.clip((13000-f)/2000, 0, 1)
    soft = (.35+.30*ratio)*safe_bins*band[:, None]
    _, y = signal.istft(spectrum*soft.astype(np.float32), fs=RATE,
        window='hann', nperseg=WINDOW, noverlap=WINDOW-HOP,
        input_onesided=True, boundary=True)
    return y[:len(x)].astype(np.float64)


class TailStream:
    """Push <=512 samples and guard rows for centers in [received,new_received).

    Finish supplies the one terminal guard at ceil(N/HOP)*HOP. Internal
    artificial right-edge guard is unused by retained synthesis samples.
    External guards must be final when supplied, not provisional estimates.
    """
    def __init__(self):
        self._x = np.empty(0, np.float32)
        self._g = np.empty((0, 3), np.float64)
        self._origin = 0
        self.received = self.emitted = self.high_water = 0
        self.guard_high_water = 0
        self.closed = False

    @property
    def buffered(self):
        return len(self._x)

    def _emit(self, count, right, terminal=None):
        start = self.emitted
        left = max(0, start-CONTEXT)
        assert left % HOP == 0
        local = self._x[left-self._origin:right-self._origin]
        first = (left-self._origin)//HOP
        last = _ceil_frames(right)-self._origin//HOP
        edge = np.zeros((1, 3)) if terminal is None else terminal
        guards = np.concatenate((self._g[first:last], edge))
        y = long_reference(local, guards)[start-left:start-left+count].copy()
        assert len(y) == count
        self.emitted += count
        keep = (max(0, self.emitted-CONTEXT)//HOP)*HOP
        self._x = self._x[keep-self._origin:].copy()
        self._g = self._g[(keep-self._origin)//HOP:].copy()
        self._origin = keep
        return start, y

    def push(self, samples, guards):
        if self.closed:
            raise RuntimeError('stream already finished')
        x = np.asarray(samples)
        if (x.ndim != 1 or len(x) > BLOCK or x.dtype.kind not in 'fiu'
                or not np.all(np.isfinite(x)) or np.any(np.abs(x.astype(np.float64)) >= .98)):
            raise ValueError('invalid mono input block')
        x = x.astype(np.float32)
        if np.any(np.abs(x) >= .98):
            raise ValueError('rounded sample outside M6 input contract')
        end = self.received + len(x)
        g = _guards(guards, _ceil_frames(end)-_ceil_frames(self.received))
        self._x = np.concatenate((self._x, x))
        self._g = np.concatenate((self._g, g))
        self.received = end
        self.high_water = max(self.high_water, len(self._x))
        self.guard_high_water = max(self.guard_high_water, len(self._g))
        assert len(self._x) <= MAX_BUFFER
        assert len(self._g) <= _ceil_frames(MAX_BUFFER)
        result = []
        while self.received-self.emitted >= BLOCK+CONTEXT:
            result.append(self._emit(BLOCK, self.emitted+BLOCK+CONTEXT))
        return result

    def finish(self, terminal_guard):
        if self.closed:
            raise RuntimeError('stream already finished')
        if self.received < WINDOW:
            raise ValueError('stream shorter than one STFT window')
        terminal = _guards(terminal_guard, 1)
        result = []
        while self.emitted < self.received:
            count = min(BLOCK, self.received-self.emitted)
            right = min(self.received, self.emitted+count+CONTEXT)
            result.append(self._emit(count, right, terminal if right == self.received else None))
        self._x = np.empty(0, np.float32)
        self._g = np.empty((0, 3), np.float64)
        self._origin = self.received
        self.closed = True
        return result
