"""Explicit active return path: validate coordinates, not dry equality."""
import os
import select
import numpy as np
from voice_m91_e_bridge import ReturnShadow
from voice_m91_shadow import HEADER, MAX_FRAMES


class AcousticReturn(ReturnShadow):
    def __init__(self, engine, fd, *, origin=0, stopping=lambda:False):
        super().__init__(engine, fd)
        self.origin = origin
        self.stopping = stopping
        self.pressure = 0
        self.peak_bypass = 0
        self.changed = 0
        self.max_delta = 0

    def _dsp_input(self,x):
        # The algorithm requires magnitude < .98. Feed a bounded analysis
        # copy only. DryShadow keeps the original signed 16-bit PCM.
        peaks=(x>32112)|(x< -32112)
        if not peaks.any():
            return x
        self.peak_bypass+=int(np.count_nonzero(peaks))
        return np.clip(x,-32112,32112).astype('<i2',copy=False)

    def send(self,packet):
        # Only the optional Python worker may wait. PipeWire callbacks keep
        # publishing dry PCM and draining replies while this pipe is full.
        while not self.return_closed and not self.stopping():
            try:
                written=os.write(self.fd,packet)
            except BlockingIOError:
                self.pressure+=1
                select.select([], [self.fd], [], .025)
                continue
            except BrokenPipeError:
                self.return_closed=True
                return False
            if written!=len(packet):raise RuntimeError('partial F return packet')
            return True
        return False

    def _consume(self, pairs):
        for a,x in pairs:
            if (a!=self.emitted or not isinstance(x,np.ndarray) or x.ndim!=1
                    or x.dtype!=np.dtype('<i2') or not 1<=len(x)<=MAX_FRAMES
                    or 2*len(x)>len(self.raw)):
                raise RuntimeError('invalid active DSP coordinate or format')
            n=2*len(x)
            raw=np.frombuffer(bytes(self.raw[:n]),dtype='<i2')
            peaks=(raw>32112)|(raw< -32112)
            if peaks.any():
                x=x.copy()
                x[peaks]=raw[peaks]
            delta=x.astype(np.int32)-raw.astype(np.int32)
            self.changed+=int(np.count_nonzero(delta))
            self.max_delta=max(self.max_delta,int(np.max(np.abs(delta))))
            del self.raw[:n]
            self.emitted+=len(x);self.output_blocks+=1
            if self.first_output_input_samples is None:
                self.first_output_input_samples=self.received
            if self.finalizing or self.return_closed:continue
            packet=HEADER.pack(b'CWP1',len(x),self.origin+a)+x.tobytes()
            if self.send(packet):self.published+=len(x)

    def active_report(self):
        return dict(peak_bypass_samples=self.peak_bypass,return_backpressure=self.pressure,
                    changed_vs_raw=self.changed,max_abs_delta_lsb=self.max_delta,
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
