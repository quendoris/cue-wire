"""Explicit active return path: validate coordinates, not dry equality."""
import os
import numpy as np
from voice_m91_e_bridge import ReturnShadow
from voice_m91_shadow import HEADER, MAX_FRAMES


class AcousticReturn(ReturnShadow):
    def __init__(self, engine, fd):
        super().__init__(engine, fd)
        self.changed = 0
        self.max_delta = 0

    def _consume(self, pairs):
        for a,x in pairs:
            if (a!=self.emitted or not isinstance(x,np.ndarray) or x.ndim!=1
                    or x.dtype!=np.dtype('<i2') or not 1<=len(x)<=MAX_FRAMES
                    or 2*len(x)>len(self.raw)):
                raise RuntimeError('invalid active DSP coordinate or format')
            n=2*len(x)
            raw=np.frombuffer(bytes(self.raw[:n]),dtype='<i2')
            delta=x.astype(np.int32)-raw.astype(np.int32)
            self.changed+=int(np.count_nonzero(delta))
            self.max_delta=max(self.max_delta,int(np.max(np.abs(delta))))
            del self.raw[:n]
            self.emitted+=len(x);self.output_blocks+=1
            if self.first_output_input_samples is None:
                self.first_output_input_samples=self.received
            if self.finalizing or self.return_closed:continue
            packet=HEADER.pack(b'CWP1',len(x),a)+x.tobytes()
            try:
                written=os.write(self.fd,packet)
            except BrokenPipeError:
                self.return_closed=True
                continue
            if written!=len(packet):raise RuntimeError('partial F return packet')
            self.published+=len(x)

    def active_report(self):
        return dict(changed_vs_raw=self.changed,max_abs_delta_lsb=self.max_delta,
                    coordinate_checked_samples=self.emitted,nonzero_weights=self.engine.nonzero_weights,
                    active_tiles=self.engine.active_tiles,service_calls=self.calls,
                    service_total_ns=self.service_total_ns,service_max_ns=self.service_max_ns)

    def finish(self):
        self._consume(self.engine.finish())
        if self.raw or self.emitted!=self.received or not self.received:
            raise RuntimeError('incomplete acoustic PCM')
        if self.changed>self.engine.nonzero_weights:
            raise RuntimeError('changed samples exceed permission count')
        return dict(input_samples=self.received,output_samples=self.emitted,
                    **self.active_report())
