"""Offline preview of audio-only E candidate; never opens any device."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import wave
import numpy as np
from voice_m89_sparse import SparseCompactStream
from voice_m92_acoustic_mask import AcousticMaskStream

SCENES = ('R2_keyboard_isolated','R4_voice_only_holdout','R5_voice_clicks_holdout')


class AcousticE(SparseCompactStream):
    def __init__(self):
        super().__init__(0,profile='strong')
        self._mask = AcousticMaskStream()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pcm(path):
    with wave.open(str(path),'rb') as f:
        if (f.getnchannels(),f.getsampwidth(),f.getframerate(),f.getcomptype())!=(1,2,48000,'NONE'):
            raise ValueError('expected 48 kHz mono PCM16')
        n=f.getnframes()
        if not 0<n<=48000*60:raise ValueError('invalid preview length')
        data=f.readframes(n)
        if len(data)!=2*n:raise ValueError('truncated WAV')
        return np.frombuffer(data,dtype='<i2').copy()


def replay(x,chunk):
    engine=AcousticE()
    output=np.empty_like(x);cursor=0
    start=time.monotonic_ns()
    def take(pairs):
        nonlocal cursor
        for a,y in pairs:
            if a!=cursor or y.dtype!=np.dtype('<i2') or y.ndim!=1 or not 0<len(y)<=len(x)-cursor:
                raise RuntimeError('invalid preview output')
            output[a:a+len(y)]=y;cursor+=len(y)
    for a in range(0,len(x),chunk):take(engine.push(x[a:a+chunk]))
    take(engine.finish())
    if cursor!=len(x):raise RuntimeError('incomplete preview')
    return output,dict(onsets=engine._mask.onsets,mask_peak=engine._mask.high_water,
        nonzero_weights=engine.nonzero_weights,active_tiles=engine.active_tiles,
        dry_tiles=engine.dry_tiles,analysis_calls=engine.spectrum.analysis_count,
        synthesis_calls=engine.spectrum.synthesis_count,
        overflow_bypassed=engine.overflow_bypassed,
        compute_ns=time.monotonic_ns()-start)


def compare(baseline,out):
    baseline=Path(baseline).resolve(strict=True)
    out=Path(out).resolve()
    if out.exists():raise FileExistsError(out)
    report=json.loads((baseline/'report.json').read_text())
    if report.get('schema')!='cuewire-M8.7g-strong-listening-v1':
        raise ValueError('expected accepted strong listening report')
    sources={}
    for scene in SCENES:
        for name in ('A_original.wav','D_engine_strong.wav'):
            key=scene+'/'+name
            p=baseline/key
            sha=digest(p)
            if sha!=report['file_sha256'][key]:raise ValueError('baseline hash mismatch: '+key)
            sources[key]=sha
    results={};files={}
    out.mkdir(parents=True,exist_ok=False)
    for scene in SCENES:
        raw=read_pcm(baseline/scene/'A_original.wav')
        accepted=read_pcm(baseline/scene/'D_engine_strong.wav')
        if len(raw)!=len(accepted):raise RuntimeError('baseline length mismatch')
        y,stats=replay(raw,512)
        other,stats2=replay(raw,137)
        if not np.array_equal(y,other):raise RuntimeError('fragmentation changed PCM: '+scene)
        for key in ('onsets','nonzero_weights','active_tiles','dry_tiles'):
            if stats[key]!=stats2[key]:raise RuntimeError('fragmentation changed counts: '+key)
        delta=y.astype(np.int32)-raw.astype(np.int32)
        changed=int(np.count_nonzero(delta))
        if changed>stats['nonzero_weights']:raise RuntimeError('changes exceed permission count')
        stats.update(samples=len(raw),changed_vs_A=changed,
                     changed_vs_D=int(np.count_nonzero(y!=accepted)),
                     max_abs_delta_lsb=int(np.max(np.abs(delta))),
                     exact_chunk_512_vs_137=True)
        results[scene]=stats
        p=out/scene/'F_acoustic_candidate.wav'
        p.parent.mkdir()
        with wave.open(str(p),'wb') as f:
            f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000)
            f.writeframes(y.tobytes())
        files[str(p.relative_to(out))]=digest(p)
    result=dict(schema='cuewire-M9.2c-acoustic-preview-v1',scenes=results,
        source_report_sha256=digest(baseline/'report.json'),source_sha256=sources,
        file_sha256=files,keyboard_opened=False,live_ready=False,
        independent_physical_holdout=False,mask_scale=0.5)
    (out/'report.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    sums={**files,'report.json':digest(out/'report.json')}
    (out/'SHA256SUMS').write_text(''.join(f'{h}  {p}\n' for p,h in sorted(sums.items())))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',required=True)
    p.add_argument('--out',required=True)
    a=p.parse_args()
    print(json.dumps(compare(a.baseline,a.out),indent=2,sort_keys=True))

if __name__=='__main__':main()
