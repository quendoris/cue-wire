"""M9.1a: foreground native capture -> E dry-shadow, no playback or files."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time
import numpy as np

from voice_m98_wire import HEADER, READ_SIZE, MAX_FRAMES, PIPE_CAP

RAW_CAP=8192


class PacketDecoder:
    def __init__(self, *, acoustic=False):
        self.acoustic=acoustic
        self.pending=bytearray()
        self.cursor=0
        self.blocks=0
        self.peak=0

    def feed(self,data):
        if not isinstance(data,bytes) or not 1<=len(data)<=READ_SIZE:
            raise ValueError('invalid pipe read')
        self.pending.extend(data)
        self.peak=max(self.peak,len(self.pending))
        out=[]
        while len(self.pending)>=HEADER.size:
            magic,n,a=HEADER.unpack_from(self.pending)
            if self.acoustic and magic==b'CWR1' and n==0 and a>self.cursor:
                del self.pending[:HEADER.size]
                self.cursor=a
                out.append((a,None))
                continue
            if magic!=b'CWP1' or not 1<=n<=MAX_FRAMES or a!=self.cursor:
                raise RuntimeError('invalid PCM packet header or coordinate')
            end=HEADER.size+2*n
            if len(self.pending)<end:break
            pcm=bytes(self.pending[HEADER.size:end])
            del self.pending[:end]
            out.append((a,pcm))
            self.cursor+=n;self.blocks+=1
        return out

    def finish(self):
        if self.pending:raise RuntimeError('truncated PCM packet')


class DryShadow:
    """Compare every returned PCM byte before discarding it.
    Never advance the event watermark: no event correction is authorized.
    """
    def __init__(self,engine):
        self.engine=engine
        self.raw=bytearray()
        self.received=self.emitted=self.peak=self.output_blocks=0
        self.first_output_input_samples=None
        self.service_max_ns=self.service_total_ns=self.calls=0

    def _consume(self,pairs):
        for a,x in pairs:
            if (a!=self.emitted or not isinstance(x,np.ndarray) or x.ndim!=1
                    or x.dtype!=np.dtype('<i2') or not 1<=len(x)<=MAX_FRAMES
                    or 2*len(x)>len(self.raw)):
                raise RuntimeError('invalid DSP output coordinate or format')
            n=2*len(x)
            if x.tobytes()!=self.raw[:n]:
                raise RuntimeError('unauthorized PCM change in dry shadow')
            del self.raw[:n]
            self.emitted+=len(x);self.output_blocks+=1
            if self.first_output_input_samples is None:
                self.first_output_input_samples=self.received

    def _dsp_input(self,x):
        if np.any(np.abs(x.astype(np.int32))>=32113):
            raise RuntimeError('input outside DSP amplitude contract')
        return x

    def push(self,a,pcm):
        if (a!=self.received or not isinstance(pcm,bytes) or
                not 2<=len(pcm)<=2*MAX_FRAMES or len(pcm)%2):
            raise RuntimeError('invalid shadow input')
        x=self._dsp_input(np.frombuffer(pcm,dtype='<i2'))
        if len(self.raw)+len(pcm)>2*RAW_CAP:
            raise RuntimeError('shadow raw capacity exceeded')
        self.raw.extend(pcm);self.received+=len(x)
        self.peak=max(self.peak,len(self.raw)//2)
        start=time.monotonic_ns()
        self._consume(self.engine.push(x))
        elapsed=time.monotonic_ns()-start
        self.service_max_ns=max(self.service_max_ns,elapsed)
        self.service_total_ns+=elapsed;self.calls+=1

    def finish(self):
        self._consume(self.engine.finish())
        if self.raw or self.emitted!=self.received or not self.received:
            raise RuntimeError('incomplete shadow PCM')
        return {'input_samples':self.received,'output_samples':self.emitted,
            'exact_pcm':True,'output_blocks':self.output_blocks,
            'raw_compare_peak_samples':self.peak,
            'first_output_input_samples':self.first_output_input_samples,
            'service_calls':self.calls,'service_total_ns':self.service_total_ns,
            'service_max_ns':self.service_max_ns}


class PatternVerifier:
    """Strict 1021-frame diagnostic ramp; arbitrary initial phase only."""
    def __init__(self):
        self.phase=None
        self.cursor=0

    def push(self,a,pcm):
        if a!=self.cursor or not isinstance(pcm,bytes) or not 2<=len(pcm)<=1024 or len(pcm)%2:
            raise RuntimeError('invalid pattern input')
        x=np.frombuffer(pcm,dtype='<i2')
        if self.phase is None:
            self.phase=int(x[0])+510
            if not 0<=self.phase<1021:raise RuntimeError('invalid test pattern initial phase')
        expected=(np.arange(len(x),dtype=np.int64)+(self.phase+a)%1021)%1021-510
        if not np.array_equal(x,expected):raise RuntimeError('synthetic source PCM pattern mismatch')
        self.cursor+=len(x)


def run(binary,serial,seconds,*,test_source_pattern=False):
    from voice_m89_sparse import SparseCompactStream
    if not serial.isascii() or not serial.isdecimal() or not 0<int(serial)<2**64:
        raise ValueError('explicit decimal source serial required')
    if not 5<=seconds<=60:raise ValueError('duration must be 5..60 seconds')
    binary=Path(binary).resolve(strict=True)
    # Compatibility probes and allocations before acquiring the microphone.
    engine=SparseCompactStream(0,profile='strong')
    shadow=DryShadow(engine);decoder=PacketDecoder()
    pattern=PatternVerifier() if test_source_pattern else None
    proc=None
    start=time.monotonic_ns()
    deadline=start+(seconds+10)*10**9
    try:
        proc=subprocess.Popen([str(binary),serial,str(seconds),str(os.getpid())],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=None,
            close_fds=True,pipesize=PIPE_CAP)
        fd=proc.stdout.fileno()
        capacity=fcntl.fcntl(fd,fcntl.F_GETPIPE_SZ)
        if not 0<capacity<=PIPE_CAP:raise RuntimeError('unexpected pipe capacity')
        os.set_blocking(fd,False)
        with selectors.DefaultSelector() as sel:
            sel.register(fd,selectors.EVENT_READ)
            while True:
                left=deadline-time.monotonic_ns()
                if left<=0:raise RuntimeError('capture time limit exceeded')
                if not sel.select(min(1.,left/1e9)):continue
                try:data=os.read(fd,READ_SIZE)
                except BlockingIOError:continue
                if not data:break
                for a,pcm in decoder.feed(data):
                    if pattern is not None:pattern.push(a,pcm)
                    shadow.push(a,pcm)
        decoder.finish()
        if proc.wait(timeout=2)!=0:raise RuntimeError('native capture failed')
        result=shadow.finish()
        if decoder.cursor!=shadow.received or decoder.blocks!=shadow.calls:
            raise RuntimeError('decoder/shadow count mismatch')
        if engine.nonzero_weights or engine.active_tiles or engine.spectrum.analysis_count or engine.spectrum.synthesis_count:
            raise RuntimeError('unapproved spectral correction')
        result.update({'schema':'cuewire-M9.1a-dry-shadow-v1','ok':True,
            'capture_packets':decoder.blocks,'pipe_capacity_bytes':capacity,
            'decoder_peak_bytes':decoder.peak,'wall_ns':time.monotonic_ns()-start,
            'nonzero_weights':engine.nonzero_weights,'active_tiles':engine.active_tiles,
            'spectral_analysis_calls':engine.spectrum.analysis_count,
            'spectral_synthesis_calls':engine.spectrum.synthesis_count,
            'keyboard_opened':False,'playback':False,'live_ready':False})
        if pattern is not None:
            if pattern.cursor!=shadow.received:raise RuntimeError('pattern count mismatch')
            result.update({'synthetic_pattern_exact':True,'pattern_checked_samples':pattern.cursor})
        return result
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            try:proc.wait(timeout=2)
            finally:proc.stdout.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--capture',required=True)
    p.add_argument('--serial',required=True)
    p.add_argument('--seconds',type=int,default=30)
    p.add_argument('--test-source-pattern',action='store_true')
    a=p.parse_args()
    def interrupt(sig,frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    try:print(json.dumps(run(a.capture,a.serial,a.seconds,test_source_pattern=a.test_source_pattern),indent=2,sort_keys=True))
    except KeyboardInterrupt:return 130
    except (ValueError,RuntimeError,OSError,subprocess.TimeoutExpired) as e:
        print(json.dumps({'schema':'cuewire-M9.1a-dry-shadow-v1','ok':False,
                          'error':str(e),'live_ready':False}))
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
