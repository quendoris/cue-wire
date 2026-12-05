"""M8.8a: overlap HPSS with mask computation, preserving cascade math."""
import numpy as np
from voice_m87_cascade import CascadeStream, _BaseTap, TAP_CAP
from voice_m87_scheduler import FRAME


class EarlyBaseTap(_BaseTap):
    """Feed HPSS on arrival of each internal raw frame, not at weight commit.

    Same mask decision schedule, exact same mixer and spectral kernel.
    A regular HPSS block cannot arrive before its weights are finalized:
    the HPSS horizon exceeds the mask and smoothing horizon.
    """
    def _submit(self, start, raw, weight):
        if start != self.weight_cursor + len(self.weights):
            raise RuntimeError('weight tap gap')
        self.weights = np.concatenate((self.weights, weight))
        self.weight_high = max(self.weight_high, len(self.weights))
        if len(self.weights) > TAP_CAP:
            raise RuntimeError('weight tap bound')
        self.nonzero_weights += int(np.count_nonzero(weight))
        self._mix.push_input(start, raw, weight)
        # Full frames have already entered HPSS independently in _tick.
        # BaseStream.finish submits the sub-frame remainder exactly once,
        # after all preceding full-frame weights have been finalized.
        if len(raw) < FRAME:
            if start != self.processed or self._hpss.received != start:
                raise RuntimeError('partial input join mismatch')
            return self._output(self._hpss.push(raw.astype(np.float64)/32768.))
        if len(raw) != FRAME:
            raise RuntimeError('unexpected weight frame size')
        return []

    def _tick(self, raw):
        start = self.processed
        if self._hpss.received != start:
            raise RuntimeError('early spectral input gap')
        out = super()._tick(raw)
        refs = self._hpss.push(raw.astype(np.float64)/32768.)
        for a, ref in refs:
            if a + len(ref) > self._mix.received:
                raise RuntimeError('spectral block arrived before finalized weights')
        out.extend(self._output(refs))
        return out


class EarlyCascadeStream(CascadeStream):
    """Opt-in scheduler experiment; no change to accepted standard/strong."""
    def __init__(self, origin_ns, *, profile='standard'):
        super().__init__(origin_ns, profile=profile)
        self.base = EarlyBaseTap(origin_ns)
