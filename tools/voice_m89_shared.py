"""M8.9b: shared immutable HPSS/Tail analysis for compact E."""
from voice_m88_compact import CompactKernel, CompactStream

SHARED_CAP = 16


class SharedAnalysis:
    def __init__(self):
        self.pending = {}
        self.produced = self.consumed = self.high_water = 0

    def put(self, j, frame):
        if j != self.produced or j in self.pending:
            raise RuntimeError('shared analysis producer gap')
        if len(self.pending) >= SHARED_CAP:
            raise RuntimeError('shared analysis capacity')
        # Inherited synthesis only reads these arrays.
        for x in frame:
            x.setflags(write=False)
        self.pending[j] = frame
        self.produced += 1
        self.high_water = max(self.high_water,len(self.pending))

    def take(self, j):
        if j != self.consumed or j not in self.pending:
            raise RuntimeError('shared analysis consumer gap')
        frame = self.pending.pop(j)
        self.consumed += 1
        return frame

    def check(self):
        if self.pending or self.produced != self.consumed:
            raise RuntimeError('unconsumed shared analysis')


class SharedHPSS(CompactKernel):
    def __init__(self, shared):
        super().__init__('hpss')
        self.shared = shared

    def _analyse(self, j):
        super()._analyse(j)
        self.shared.put(j,self._frames[j])


class SharedTail(CompactKernel):
    def __init__(self, shared):
        super().__init__('tail')
        self.shared = shared

    def _analyse(self, j):
        # The producer and consumer receive identical raw, window, hop,
        # and frequency median. Keep independent synthesis/guard state.
        self._frames[j] = self.shared.take(j)
        self.analysis_frames += 1
        self.high_water_frames = max(self.high_water_frames,len(self._frames))
        keep = min(self.received,max(0,self.analysis_frames*self.hop-self.window//2))
        self._samples = self._samples[keep-self._origin:].copy()
        self._origin = keep


class SharedCompactStream(CompactStream):
    """Opt-in E implementation; no change to old E or any audio math."""
    def __init__(self,origin_ns,*,profile='strong'):
        super().__init__(origin_ns,profile=profile)
        self.shared = SharedAnalysis()
        self._hpss = SharedHPSS(self.shared)
        self.tail = SharedTail(self.shared)
        for field in ('window','hop','freq_median'):
            if getattr(self._hpss,field) != getattr(self.tail,field):
                raise RuntimeError('incompatible shared analysis geometry')
        self._kernels = {'hpss':self._hpss,'attack':self.attack,'tail':self.tail}

    def _feed_refs(self,start,raw):
        super()._feed_refs(start,raw)
        self.shared.check()

    def finish(self):
        out = super().finish()
        self.shared.check()
        return out
