"""M8.6c: offline sample-clock/event evidence fusion; no audio modification."""
from typing import NamedTuple

RATE = 48000
FRAME = 240
PRE = 576
POST = 6000
HORIZON = RATE
MAX_EVENTS = 4096
KINDS = ('keyboard_press', 'keyboard_release', 'mouse_press', 'mouse_release')


def sample_anchor(timestamp_ns, origin_ns):
    """Nearest sample, ties to even, integer arithmetic (nominal clock)."""
    if type(timestamp_ns) is not int or type(origin_ns) is not int:
        raise ValueError('expected integer nanoseconds')
    q, r = divmod((timestamp_ns-origin_ns)*RATE, 10**9)
    return q + int(2*r > 10**9 or (2*r == 10**9 and q % 2 == 1))


class Decision(NamedTuple):
    start: int
    end: int
    event_status: str
    periodic_hold: bool | None
    broadband_hold: bool | None
    protection: str


class Fusion:
    """Sequential 5 ms frame summaries, not per-sample correction masks.

    advance seals all event anchors strictly below its exclusive watermark.
    Anchors use nominal sample coordinates; external clock calibration is
    required. Unknown frames never authorize suppression or get revised.
    """
    def __init__(self, origin_ns):
        if type(origin_ns) is not int:
            raise ValueError('expected integer origin')
        self.origin_ns = origin_ns
        self.watermark = self.cursor = 0
        self._events = []
        self.closed = False

    def advance(self, watermark, events):
        if self.closed:
            raise RuntimeError('fusion closed')
        if (type(watermark) is not int or watermark < self.watermark
                or watermark > self.cursor+HORIZON):
            raise ValueError('invalid event watermark')
        if not isinstance(events, (list, tuple)) or len(events)>MAX_EVENTS:
            raise ValueError('invalid event batch')
        batch = []
        for event in events:
            if (type(event) is not dict or set(event) != {'kind','t_monotonic_ns'}
                    or event['kind'] not in KINDS):
                raise ValueError('invalid anonymous event')
            anchor = sample_anchor(event['t_monotonic_ns'], self.origin_ns)
            if not self.watermark <= anchor < watermark:
                raise ValueError('late or unsealed event anchor')
            batch.append((anchor, event['kind']))
        retained = [e for e in self._events+batch if e[0]+POST>self.cursor]
        if len(retained)>MAX_EVENTS:
            raise ValueError('event capacity exceeded')
        self._events = sorted(retained)
        self.watermark = watermark

    def resolve(self, periodic=None, broadband=None):
        if self.closed:
            raise RuntimeError('fusion closed')
        start, end = self.cursor, self.cursor+FRAME
        flags = []
        for row in (periodic,broadband):
            if row is None:
                flags.append(None)
            else:
                if getattr(row,'end_sample',None) != end or type(getattr(row,'held',None)) is not bool:
                    raise ValueError('misaligned or malformed acoustic evidence')
                flags.append(row.held)
        # An anchor at end+PRE cannot overlap [start,end).
        if self.watermark < end+PRE:
            status = 'unknown'
        else:
            kinds = {kind.split('_')[0] for anchor,kind in self._events
                     if anchor-PRE < end and anchor+POST > start}
            status = 'mixed' if len(kinds)==2 else next(iter(kinds),'none')
        protection = 'protect' if True in flags else 'unknown'
        result = Decision(start,end,status,*flags,protection)
        self.cursor = end
        self._events = [e for e in self._events if e[0]+POST>end]
        return result

    def finish(self):
        if self.closed:
            raise RuntimeError('fusion closed')
        self.closed = True
        self._events.clear()
