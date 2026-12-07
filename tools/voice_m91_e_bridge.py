"""Finite supervised native bridge with exact dry E return PCM."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time
from voice_m91_shadow import DryShadow, PacketDecoder, HEADER, PIPE_CAP, READ_SIZE


class ReturnShadow(DryShadow):
    def __init__(self, engine, fd):
        super().__init__(engine)
        self.fd = fd
        self.published = 0
        self.return_closed = False
        self.finalizing = False

    def _consume(self, pairs):
        for a, x in pairs:
            super()._consume([(a, x)])
            if self.finalizing or self.return_closed:
                continue
            packet = HEADER.pack(b'CWP1', len(x), a) + x.tobytes()
            try:
                n = os.write(self.fd, packet)
            except BrokenPipeError:
                # Normal native stop can close the return pipe before
                # the final captured packets are drained. Require exit 0.
                self.return_closed = True
                continue
            if n != len(packet):
                raise RuntimeError('partial E return packet')
            self.published += len(x)


def run(binary, serial, seconds, *, engine_factory=None):
    if engine_factory is None:
        from voice_m89_sparse import SparseCompactStream
        engine_factory = SparseCompactStream
    if not serial.isascii() or not serial.isdecimal() or not 0 < int(serial) < 2**64:
        raise ValueError('explicit decimal physical source serial required')
    if not 10 <= seconds <= 120:
        raise ValueError('duration must be 10..120 seconds')
    binary = Path(binary).resolve(strict=True)
    engine = engine_factory(0, profile='strong')
    decoder = PacketDecoder()
    start = time.monotonic_ns()
    deadline = start + (seconds + 10)*10**9
    proc = None
    try:
        proc = subprocess.Popen([str(binary), serial, str(seconds), str(os.getpid())],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=None, close_fds=True, pipesize=PIPE_CAP)
        incoming, outgoing = proc.stdout.fileno(), proc.stdin.fileno()
        caps = [fcntl.fcntl(fd, fcntl.F_GETPIPE_SZ) for fd in (incoming, outgoing)]
        if any(not 0 < cap <= PIPE_CAP for cap in caps):
            raise RuntimeError('unexpected pipe capacity')
        for fd in (incoming, outgoing):
            os.set_blocking(fd, False)
        shadow = ReturnShadow(engine, outgoing)
        with selectors.DefaultSelector() as sel:
            sel.register(incoming, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic_ns()
                if left <= 0:
                    raise RuntimeError('native bridge time limit exceeded')
                if not sel.select(min(1., left/1e9)):
                    continue
                try:
                    data = os.read(incoming, READ_SIZE)
                except BlockingIOError:
                    continue
                if not data:
                    break
                for a, pcm in decoder.feed(data):
                    shadow.push(a, pcm)
        decoder.finish()
        if proc.wait(timeout=2) != 0:
            raise RuntimeError('native bridge failed')
        # Never publish an EOF flush to a stopped device.
        shadow.finalizing = True
        result = shadow.finish()
        if decoder.cursor != shadow.received or decoder.blocks != shadow.calls:
            raise RuntimeError('decoder/shadow count mismatch')
        if engine.nonzero_weights or engine.active_tiles or engine.spectrum.analysis_count or engine.spectrum.synthesis_count:
            raise RuntimeError('unapproved spectral correction')
        result.update(schema='cuewire-M9.1d-e-supervisor-v1', ok=True,
                      returned_to_pipe_frames=shadow.published,
                      verified_not_returned_frames=shadow.emitted-shadow.published,
                      return_pipe_closed_early=shadow.return_closed,
                      capture_packets=decoder.blocks, pipe_capacity_bytes=caps,
                      decoder_peak_bytes=decoder.peak, wall_ns=time.monotonic_ns()-start,
                      keyboard_opened=False, correction_enabled=False, live_ready=False)
        return result
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            try:
                proc.wait(timeout=2)
            finally:
                proc.stdin.close()
                proc.stdout.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bridge', required=True)
    p.add_argument('--serial', required=True)
    p.add_argument('--seconds', type=int, default=120)
    a = p.parse_args()
    def interrupt(sig, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        print(json.dumps(run(a.bridge, a.serial, a.seconds), indent=2, sort_keys=True))
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        print(json.dumps({'schema':'cuewire-M9.1d-e-supervisor-v1','ok':False,
                          'error':str(e),'live_ready':False}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
