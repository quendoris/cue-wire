"""M8.5a: bounded streaming reproduction of the frozen M6-007 short reference.

This is ONLY the short spectral reference, operating on already processed
C006-equivalent mono samples. No event capture, pitch guard, audio routing,
antiwave application, or real-time deadline claim. Finite-stream boundary
semantics match the frozen SciPy short STFT pipeline.
"""
from __future__ import annotations

import numpy as np
from scipy import signal, ndimage

RATE = 48000
WINDOW = 512
HOP = 128
MEDIAN_FRAMES = 25
BLOCK = 512
# Synthesis half-window + median radius in hops + analysis half-window.
CONTEXT = WINDOW + (MEDIAN_FRAMES // 2) * HOP
MAX_BUFFER = 2 * CONTEXT + 2 * BLOCK


def short_reference(samples: np.ndarray) -> np.ndarray:
    """The exact short-reference calculation from frozen M6-007.

    No claim to implement the other stages of spectral_references().
    """
    x = np.asarray(samples)
    if x.ndim != 1 or len(x) < WINDOW or not np.all(np.isfinite(x)):
        raise ValueError("need finite mono PCM, at least one STFT window")
    if np.max(np.abs(x)) >= .98:
        raise ValueError("outside frozen M6 input amplitude contract")
    f, _, spectrum = signal.stft(
        x.astype(np.float32), fs=RATE, window="hann",
        nperseg=WINDOW, noverlap=WINDOW-HOP,
        boundary="zeros", padded=True)
    amplitude = np.abs(spectrum)
    harmonic = ndimage.median_filter(amplitude, size=(1, MEDIAN_FRAMES), mode="reflect")
    percussive = ndimage.median_filter(amplitude, size=(19, 1), mode="reflect")
    frac = percussive**2 / (percussive**2 + harmonic**2 + 1e-13)
    weight = np.clip((f-1000)/1000, 0, 1)**2
    weight *= np.clip((14000-f)/2000, 0, 1)
    _, out = signal.istft(
        spectrum*(frac*weight[:, None]).astype(np.float32),
        fs=RATE, window="hann", nperseg=WINDOW,
        noverlap=WINDOW-HOP, input_onesided=True, boundary=True)
    return out[:len(x)].astype(np.float64)


class AttackStream:
    """Accept <= BLOCK samples per push; emit (absolute_start, reference).

    Exactly BLOCK samples per regular emission; final partial block only
    at explicit EOF. All processing contexts start on the global hop grid.
    No history growth with duration. No input/output on the system.
    """
    def __init__(self):
        self._buffer = np.empty(0, dtype=np.float32)
        self._origin = 0
        self.received = 0
        self.emitted = 0
        self.closed = False
        self.high_water = 0

    @property
    def buffered(self):
        return len(self._buffer)

    def _emit(self, count, right):
        start = self.emitted
        left = max(0, start-CONTEXT)
        assert left % HOP == 0
        assert self._origin <= left <= start < right <= self.received
        local = self._buffer[left-self._origin:right-self._origin]
        ref = short_reference(local)
        result = ref[start-left:start-left+count].copy()
        assert len(result) == count
        self.emitted += count
        keep = max(0, self.emitted-CONTEXT)
        self._buffer = self._buffer[keep-self._origin:].copy()
        self._origin = keep
        return start, result

    def push(self, samples):
        if self.closed:
            raise RuntimeError("stream already finished")
        x = np.asarray(samples)
        if x.ndim != 1 or len(x) > BLOCK or x.dtype.kind not in "fiu":
            raise ValueError("invalid mono input block")
        if not np.all(np.isfinite(x)) or np.any(np.abs(x.astype(np.float64)) >= .98):
            raise ValueError("invalid M6 input samples")
        x = x.astype(np.float32)
        # Check after conversion too: the accepted reference validates
        # the actual amplitude presented to the kernel.
        if np.any(np.abs(x) >= .98):
            raise ValueError("rounded sample outside M6 input contract")
        self._buffer = np.concatenate((self._buffer, x))
        self.received += len(x)
        self.high_water = max(self.high_water, self.buffered)
        assert self.buffered <= MAX_BUFFER
        result = []
        while self.received-self.emitted >= BLOCK+CONTEXT:
            result.append(self._emit(BLOCK, self.emitted+BLOCK+CONTEXT))
        return result

    def finish(self):
        if self.closed:
            raise RuntimeError("stream already finished")
        if self.received < WINDOW:
            raise ValueError("stream shorter than one STFT window")
        result = []
        while self.emitted < self.received:
            count = min(BLOCK, self.received-self.emitted)
            result.append(self._emit(count, min(self.received, self.emitted+count+CONTEXT)))
        self._buffer = np.empty(0, dtype=np.float32)
        self._origin = self.received
        self.closed = True
        return result
