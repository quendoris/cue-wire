#!/usr/bin/env python3
"""Private M8.7f A/B/C replay. No capture, playback or live routing."""
import argparse
import json
import os
from pathlib import Path
import shutil
import time
import wave
import numpy as np
from voice_m87_cascade import CascadeStream
from voice_m86_fusion import sample_anchor, PRE, KINDS

SCENES = {
    'R2_keyboard_isolated':'keyboard_isolated',
    'R4_voice_only_holdout':'voice_only_holdout',
    'R5_voice_clicks_holdout':'voice_clicks_holdout',
}


def replay(raw,events,offsets,origin,chunk=512,*,profile='standard',stream_type=CascadeStream):
    if type(chunk) is not int or not 1<=chunk<=512:
        raise ValueError('invalid chunk')
    if set(offsets)!=set(KINDS) or any(type(v) is not int for v in offsets.values()):
        raise ValueError('invalid calibrated offsets')
    corrected=[]
    for e in events:
        if type(e) is not dict or set(e)!={'kind','t_monotonic_ns'} or e['kind'] not in KINDS or type(e['t_monotonic_ns']) is not int:
            raise ValueError('invalid anonymous event')
        t=e['t_monotonic_ns']-offsets[e['kind']]*1000000
        a=sample_anchor(t,origin)
        if a<0: raise ValueError('negative calibrated anchor')
        corrected.append((a,{'kind':e['kind'],'t_monotonic_ns':t}))
    corrected.sort(key=lambda z:z[0])
    s=stream_type(origin,profile=profile)
    idx=0; cursor=0; out=np.empty_like(raw)
    def collect(pairs):
        nonlocal cursor
        for a,pcm in pairs:
            if a!=cursor or a+len(pcm)>len(raw): raise RuntimeError('PCM join gap')
            out[a:a+len(pcm)]=pcm; cursor+=len(pcm)
    start=time.perf_counter()
    for i in range(0,len(raw),chunk):
        end=min(i+chunk,len(raw)); w=end+PRE; begin=idx
        while idx<len(corrected) and corrected[idx][0]<w: idx+=1
        s.advance(w,[e for _,e in corrected[begin:idx]])
        collect(s.push(raw[i:end]))
    collect(s.finish())
    if cursor!=len(raw): raise RuntimeError('PCM length mismatch')
    return out,{'compute_seconds':time.perf_counter()-start,
        'samples':len(raw),'base_nonzero_weights':s.base.nonzero_weights,
        'residual_changed_samples':s.residual_changed,
        'changed_vs_raw':int(np.count_nonzero(out!=raw)),
        'base_overflow_bypassed':s.base._mix.overflow_bypassed,
        'residual_overflow_bypassed':s.overflow_bypassed,
        'unsafe_analysis_samples':s.unsafe_analysis,
        'peak_residual_queue':s.high_water,
        'peak_weight_tap':s.base.weight_high,'peak_pitch_rows':s.base.pitch_high,
        'events_after_replay_watermark':len(corrected)-idx}


def read_pcm(path):
    if path.is_symlink(): raise ValueError('linked WAV')
    with wave.open(str(path),'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getcomptype())!=(1,2,48000,'NONE'):
            raise ValueError('unexpected WAV format')
        n=w.getnframes(); b=w.readframes(n)
    if len(b)!=2*n: raise ValueError('truncated WAV')
    return np.frombuffer(b,dtype='<i2')


def run(source,alignment,hybrid,out):
    from voice_m6_physical_event_align import read_capture,digest
    from voice_m6_physical_click_ab import (
        SOURCE_MIC_SHA,SOURCE_EVENTS_SHA,SOURCE_MANIFEST_SHA,
        ALIGN_REPORT_SHA,validate_alignment,wav_write,phase_bounds)
    os.umask(0o077)
    if any(p.is_symlink() for p in (source,alignment,hybrid,out)):
        raise ValueError('linked input or output')
    source,alignment,hybrid=(p.resolve(strict=True) for p in (source,alignment,hybrid))
    out=out.absolute()
    if (source.name!='M6-physical-events-001' or source.parent.name!='voice-aec'
            or source.parent.parent.name!='.audit'
            or alignment.parent.parent!=source.parent or hybrid.parent!=source.parent
            or hybrid.name!='M8-hybrid-listening-001'
            or out.parent.resolve(strict=True)!=source.parent or out.exists()):
        raise ValueError('expected private pinned inputs and new sibling output')
    manifest,mic,events=read_capture(source)
    pins={source/'microphone.wav':SOURCE_MIC_SHA,source/'anonymous-events.jsonl':SOURCE_EVENTS_SHA,
          source/'manifest.json':SOURCE_MANIFEST_SHA,alignment:ALIGN_REPORT_SHA}
    def check():
        for path,sha in pins.items():
            if digest(path)!=sha: raise ValueError('source digest mismatch: '+path.name)
    check()
    offsets=validate_alignment(source,alignment,manifest)
    report_path=hybrid/'report.json'
    report_sha=digest(report_path)
    old=json.loads(report_path.read_text(encoding='utf-8'))
    if (old.get('schema')!='cuewire-M8.7a-hybrid-listening-v1'
            or old.get('source_mic_sha256')!=SOURCE_MIC_SHA
            or old.get('source_alignment_sha256')!=ALIGN_REPORT_SHA
            or old.get('common_gain')!=1.0):
        raise ValueError('wrong hybrid report')
    expected={f'{scene}/{name}' for scene in SCENES for name in ('A_original.wav','B_engine_hybrid.wav')}
    hashes=old['file_sha256']
    if set(hashes)!=expected: raise ValueError('unexpected hybrid file inventory')
    sum_path=hybrid/'SHA256SUMS'
    sum_sha=digest(sum_path); recorded={}
    for line in sum_path.read_text(encoding='utf-8').splitlines():
        sha,sep,name=line.partition('  ')
        if not sep or name in recorded: raise ValueError('invalid hybrid SHA256SUMS')
        recorded[name]=sha
    if recorded!={**hashes,'report.json':report_sha}:
        raise ValueError('hybrid manifest mismatch')
    pins.update({hybrid/name:sha for name,sha in hashes.items()})
    pins.update({report_path:report_sha,sum_path:sum_sha})
    check()
    raw=np.rint(mic*32768.).astype('<i2')
    by={p['phase']:p for p in manifest['phases']}; bounds={}; old_pcm={}
    for label,phase in SCENES.items():
        a,b=phase_bounds(by[phase],manifest['session_start_monotonic_ns'],len(raw))
        bounds[label]=(a,b)
        folder=hybrid/label
        if folder.is_symlink(): raise ValueError('linked hybrid scene')
        aa=read_pcm(folder/'A_original.wav'); bb=read_pcm(folder/'B_engine_hybrid.wav')
        if not np.array_equal(aa,raw[a:b]) or len(bb)!=len(aa):
            raise ValueError('hybrid source PCM mismatch')
        old_pcm[label]=bb
    result,stats=replay(raw,events,offsets,manifest['session_start_monotonic_ns'])
    check()
    report={'schema':'cuewire-M8.7f-cascade-listening-v1','source_mic_sha256':SOURCE_MIC_SHA,
        'source_alignment_sha256':ALIGN_REPORT_SHA,'hybrid_report_sha256':report_sha,
        'common_gain':1.0,'candidate_legacy_C005':False,'live_ready':False,
        'independent_physical_holdout':False,'stats':stats,'scenes':{},'file_sha256':{}}
    out.mkdir(mode=0o700)
    for label,(a,b) in bounds.items():
        folder=out/label; folder.mkdir(mode=0o700)
        for name in ('A_original.wav','B_engine_hybrid.wav'):
            dest=folder/name
            with (hybrid/label/name).open('rb') as src,dest.open('xb') as dst: shutil.copyfileobj(src,dst)
            if digest(dest)!=hashes[f'{label}/{name}']: raise RuntimeError('copied A/B differs')
            report['file_sha256'][f'{label}/{name}']=digest(dest)
        c=folder/'C_engine_cascade.wav'; wav_write(c,result[a:b])
        report['file_sha256'][f'{label}/{c.name}']=digest(c)
        report['scenes'][label]={'samples':b-a,
            'changed_vs_A':int(np.count_nonzero(result[a:b]!=raw[a:b])),
            'changed_vs_B':int(np.count_nonzero(result[a:b]!=old_pcm[label]))}
    check()
    path=out/'report.json'
    path.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    sums={**report['file_sha256'],path.name:digest(path)}
    (out/'SHA256SUMS').write_text(''.join(f'{v}  {k}\n' for k,v in sorted(sums.items())),encoding='utf-8')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('capture','alignment','hybrid','out'): p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(run(a.capture,a.alignment,a.hybrid,a.out),indent=2,sort_keys=True))
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,wave.Error) as e:
        p.exit(1,'ERROR: '+str(e)+'\n')
