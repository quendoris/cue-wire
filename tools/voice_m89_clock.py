"""M8.9f: bounded interval mapping from monotonic time to PCM coordinates."""
from fractions import Fraction
from typing import NamedTuple

RATE = 48000
NS = 10**9
PPM = 10**6


class Anchor(NamedTuple):
    sample: int
    earliest_ns: int
    latest_ns: int


class Interval(NamedTuple):
    first: int
    last: int

    @property
    def unique(self):
        return self.first == self.last


class ClockMap:
    """Conditional bound, not an estimator of actual device timestamps.

    Each observation brackets the physical time of an absolute PCM
    coordinate. Caller must establish that semantic and clock domain.
    Drift bound applies to every interval, not just average sample rate.
    Only the latest observation is used for projection; adjacent
    observations are checked for necessary consistency. No events stored.
    """
    def __init__(self, *, drift_ppm=200, horizon_ns=100000000):
        if type(drift_ppm) is not int or not 0 <= drift_ppm <= 10000:
            raise ValueError('invalid drift bound')
        if type(horizon_ns) is not int or not 0 < horizon_ns <= NS:
            raise ValueError('invalid horizon')
        self.horizon_ns = horizon_ns
        self._lo = Fraction(RATE*(PPM-drift_ppm), NS*PPM)
        self._hi = Fraction(RATE*(PPM+drift_ppm), NS*PPM)
        self.anchor = None
        self.fault = None

    def _open(self):
        if self.fault is not None:
            raise RuntimeError('clock map fault: '+self.fault)

    def _fail(self, reason):
        self.fault = reason
        raise RuntimeError(reason)

    def _bounds(self, earliest, latest):
        a = self.anchor
        d0, d1 = earliest-a.latest_ns, latest-a.earliest_ns
        if max(abs(d0),abs(d1)) > self.horizon_ns:
            raise ValueError('timestamp outside calibrated horizon')
        low = a.sample + d0*(self._hi if d0<0 else self._lo)
        high = a.sample + d1*(self._lo if d1<0 else self._hi)
        return low,high

    def observe(self, sample, earliest_ns, latest_ns):
        self._open()
        if (any(type(v) is not int for v in (sample,earliest_ns,latest_ns))
                or sample<0 or earliest_ns<0 or latest_ns<earliest_ns
                or latest_ns-earliest_ns>self.horizon_ns):
            self._fail('invalid observation')
        a=self.anchor
        if a is not None:
            if sample<=a.sample or earliest_ns<a.latest_ns:
                self._fail('nonmonotonic observation')
            try:
                low,high=self._bounds(earliest_ns,latest_ns)
            except ValueError:
                self._fail('observation gap exceeds horizon')
            if not low<=sample<=high:
                self._fail('inconsistent clock observation')
        self.anchor=Anchor(sample,earliest_ns,latest_ns)

    def project(self, earliest_ns, latest_ns=None):
        """Inclusive bounds of possible nearest-even integer coordinates."""
        self._open()
        if self.anchor is None:raise ValueError('no clock observation')
        if latest_ns is None:latest_ns=earliest_ns
        if (type(earliest_ns) is not int or type(latest_ns) is not int
                or earliest_ns<0 or latest_ns<earliest_ns):
            raise ValueError('invalid timestamp bracket')
        low,high=self._bounds(earliest_ns,latest_ns)
        return Interval(round(low),round(high))

    def unique_anchor(self, earliest_ns, latest_ns=None):
        r=self.project(earliest_ns,latest_ns)
        if not r.unique or r.first<0:
            raise ValueError('ambiguous or pre-origin event')
        return r.first

    def watermark_bound(self, unseen_from_ns, max_offset_ns):
        """Conditional exclusive sample watermark, never optimistic.

        Acquisition must guarantee all events with original timestamps
        below unseen_from_ns have been delivered. Subtract the maximum
        possible class offset before projection. All unseen corrected
        anchors are >= this bound if the stated assumptions hold.
        Does not track acquisition or validate delivery completeness.
        """
        if (type(unseen_from_ns) is not int or type(max_offset_ns) is not int
                or max_offset_ns<0 or unseen_from_ns<max_offset_ns):
            raise ValueError('invalid completeness bound')
        return max(0,self.project(unseen_from_ns-max_offset_ns).first)
