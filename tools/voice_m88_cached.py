"""M8.8c: memoize finalized event peak decisions, preserve mask semantics."""
from voice_m87_event_mask import EventMaskStream, SEARCH, FRAME, POST, MAX_EVENTS
from voice_m88_ready import ReadyBaseTap, ReadyCascadeStream


class CachedMaskStream(EventMaskStream):
    """Cache only decisions whose complete search window has arrived.

    None/unknown is immutable once that window is closed: earlier rows
    cannot be replaced and subsequent evidence cannot enter the window.
    Keep each decision until its anchor expires in the original stream.
    """
    def __init__(self, origin_ns):
        super().__init__(origin_ns)
        self._bounds_cache = {}
        self.bounds_calls = self.bounds_evaluations = self.cache_high = 0

    def _bounds(self, anchor):
        self.bounds_calls += 1
        if anchor in self._bounds_cache:
            return self._bounds_cache[anchor]
        result = super()._bounds(anchor)
        self.bounds_evaluations += 1
        last = ((anchor+SEARCH)//FRAME)*FRAME
        if last <= self.received:
            self._bounds_cache[anchor] = result
            self.cache_high = max(self.cache_high, len(self._bounds_cache))
            if len(self._bounds_cache)>MAX_EVENTS:
                raise RuntimeError('event decision cache bound')
        return result

    def _emit(self, eof=False):
        block = super()._emit(eof)
        if self._bounds_cache:
            self._bounds_cache = {a:v for a,v in self._bounds_cache.items()
                                  if a+POST>self.cursor}
        return block

    def finish(self):
        out = super().finish()
        self._bounds_cache.clear()
        return out


class CachedBaseTap(ReadyBaseTap):
    def __init__(self, origin_ns):
        super().__init__(origin_ns)
        self._mask = CachedMaskStream(origin_ns)


class CachedCascadeStream(ReadyCascadeStream):
    """Opt-in exact-computation candidate; same readiness as M8.8b."""
    def __init__(self, origin_ns, *, profile='standard'):
        super().__init__(origin_ns, profile=profile)
        self.base = CachedBaseTap(origin_ns)
