"""M8.8b: exact overlap-add readiness, smaller aligned emission blocks."""
import numpy as np
from voice_m85_incremental_stream import IncrementalStream
from voice_m88_early_hpss import EarlyBaseTap, EarlyCascadeStream

OUTPUT_BLOCK = 256


class ReadyKernel(IncrementalStream):
    """Same analysis, synthesis, reflection and accumulation order.

    A sample strictly before the left edge of the next unsynthesized
    frame cannot receive any further overlap-add contribution.
    Emit only complete 256-sample blocks in regular operation.
    """
    def _drain(self, eof=False):
        total = self._ceil(self.received)+1 if eof else None
        output = []
        while (self.analysis_frames < total if eof else
               self.analysis_frames*self.hop+self.window//2 <= self.received):
            self._analyse(self.analysis_frames)
            while self.synthesis_frames+self.radius < self.analysis_frames:
                self._synth(self.synthesis_frames, self.analysis_frames)
        if eof:
            while self.synthesis_frames < total:
                self._synth(self.synthesis_frames, total)
        ready = self.received if eof else min(
            self.received, max(0,self.synthesis_frames*self.hop-self.window//2))
        while self.emitted < self.received and (
                eof or ready-self.emitted >= OUTPUT_BLOCK):
            count = min(OUTPUT_BLOCK,self.received-self.emitted)
            if self.emitted+count > ready or len(self._acc)<count or len(self._norm)<count:
                raise RuntimeError('unfinalized spectral output')
            y = self._acc[:count]/np.where(self._norm[:count]>1e-10,self._norm[:count],1.0)
            output.append((self.emitted,y.astype(np.float64)))
            self._acc = self._acc[count:].copy()
            self._norm = self._norm[count:].copy()
            self.emitted += count
        return output


class ReadyBaseTap(EarlyBaseTap):
    def __init__(self, origin_ns):
        super().__init__(origin_ns)
        self._hpss = ReadyKernel('hpss')


class ReadyCascadeStream(EarlyCascadeStream):
    """Opt-in experiment, no change to old constructors or gain policy.

    Regular output blocks are 256 samples. Terminal block may be shorter;
    inherited dry shortcut for streams under 2048 may use 512 blocks.
    """
    def __init__(self, origin_ns, *, profile='standard'):
        super().__init__(origin_ns,profile=profile)
        self.base = ReadyBaseTap(origin_ns)
        self.attack = ReadyKernel('attack')
        self.tail = ReadyKernel('tail')
