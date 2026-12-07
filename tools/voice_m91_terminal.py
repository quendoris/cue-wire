"""Foreground CueWire E transport. No automatic devices, files or restart."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import selectors
import signal
import socket
import subprocess
from voice_m91_e_bridge import ReturnShadow
from voice_m91_shadow import PacketDecoder, PIPE_CAP, READ_SIZE


def physical_serial(objects, name):
    if not name.startswith('alsa_input.'):
        raise ValueError('explicit ALSA physical node.name required')
    nodes = [x.get('info', {}).get('props', {}) for x in objects
             if x.get('type') == 'PipeWire:Interface:Node']
    if any(p.get('node.name') in ('cuewire-m91-e-source', 'cuewire-m91-e-capture') for p in nodes):
        raise RuntimeError('existing CueWire E node; stop its owner first')
    matches = [p for p in nodes if p.get('node.name') == name
               and p.get('media.class') == 'Audio/Source'
               and p.get('node.virtual') not in (True, 'true', 1)]
    if len(matches) != 1:
        raise ValueError('expected exactly one physical Audio/Source node')
    serial = str(matches[0]['object.serial'])
    if not serial.isascii() or not serial.isdecimal() or not 0 < int(serial) < 2**64:
        raise ValueError('invalid physical object.serial')
    return serial


def run_foreground(binary, serial, stopping, *, engine_factory=None, acoustic=False):
    if acoustic:
        from voice_m92_active_return import AcousticReturn
        if engine_factory is None:
            from voice_m92_acoustic_preview import AcousticE
            engine_factory=AcousticE
        engine=engine_factory()
    else:
        if engine_factory is None:
            from voice_m89_sparse import SparseCompactStream
            engine_factory=SparseCompactStream
        engine=engine_factory(0, profile='strong')
    binary = Path(binary).resolve(strict=True)
    decoder = PacketDecoder()
    if stopping():
        return {'interrupted': True, 'native_started': False}
    proc = None
    try:
        cmd=[str(binary), serial, '0', str(os.getpid())]
        if acoustic:cmd.append('--acoustic')
        proc = subprocess.Popen(cmd,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=None, close_fds=True, pipesize=PIPE_CAP)
        print(f'[cuewire] supervisor_pid={os.getpid()} native_pid={proc.pid}', flush=True)
        incoming, outgoing = proc.stdout.fileno(), proc.stdin.fileno()
        caps = [fcntl.fcntl(fd, fcntl.F_GETPIPE_SZ) for fd in (incoming, outgoing)]
        if any(not 0 < cap <= PIPE_CAP for cap in caps):
            raise RuntimeError('unexpected pipe capacity')
        for fd in (incoming, outgoing):
            os.set_blocking(fd, False)
        shadow = AcousticReturn(engine, outgoing) if acoustic else ReturnShadow(engine, outgoing)
        with selectors.DefaultSelector() as sel:
            sel.register(incoming, selectors.EVENT_READ)
            while not stopping():
                if not sel.select(.1):
                    continue
                try:
                    data = os.read(incoming, READ_SIZE)
                except BlockingIOError:
                    continue
                if not data:
                    break
                for a, pcm in decoder.feed(data):
                    if stopping():
                        break
                    shadow.push(a, pcm)
        if stopping():
            result={'interrupted': True, 'native_pid': proc.pid,
                    'input_samples_observed': shadow.received,
                    'returned_to_pipe_frames': shadow.published,
                    'complete_session_verified': False}
            if acoustic:result.update(shadow.active_report())
            else:result['output_samples_verified']=shadow.emitted
            return result
        decoder.finish()
        if proc.wait(timeout=2) != 0:
            if stopping():
                return {'interrupted': True, 'native_pid': proc.pid,
                        'complete_session_verified': False}
            raise RuntimeError('native bridge failed')
        shadow.finalizing = True
        result = shadow.finish()
        if decoder.cursor != shadow.received or decoder.blocks != shadow.calls:
            raise RuntimeError('decoder/shadow count mismatch')
        if not acoustic and (engine.nonzero_weights or engine.active_tiles or engine.spectrum.analysis_count or engine.spectrum.synthesis_count):
            raise RuntimeError('unapproved spectral correction')
        result.update(interrupted=False, complete_session_verified=True,
                      returned_to_pipe_frames=shadow.published, native_pid=proc.pid)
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
    p.add_argument('--mic', required=True)
    p.add_argument('--bridge', required=True)
    p.add_argument('--acoustic',action='store_true',help='explicit experimental acoustic F processing')
    a = p.parse_args()
    requested = False
    def stop(sig, frame):
        nonlocal requested
        requested = True
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        # Linux abstract socket: process-owned lock, no filesystem residue.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as lock:
            lock.bind('\0cuewire-e-' + str(os.getuid()))
            if requested:
                return 130
            dump = subprocess.run(['pw-dump'], check=True, stdout=subprocess.PIPE,
                                  stdin=subprocess.DEVNULL, timeout=4)
            serial = physical_serial(json.loads(dump.stdout), a.mic)
            if requested:
                return 130
            print('[cuewire] '+('F acoustic experimental' if a.acoustic else 'E dry validation')+'; select CueWire in the game. Ctrl+C stops.', flush=True)
            result = run_foreground(a.bridge, serial, lambda: requested, acoustic=a.acoustic)
        result.update(schema='cuewire-M9.2a-terminal-v1', native_reaped=True,
                      correction_enabled=a.acoustic, live_ready=False)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 130 if result['interrupted'] else 0
    except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as e:
        if requested:
            return 130
        print(json.dumps({'schema':'cuewire-M9.2a-terminal-v1','ok':False,'error':str(e)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
