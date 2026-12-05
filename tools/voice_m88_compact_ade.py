#!/usr/bin/env python3
"""M8.8d private compact profile comparison; copies accepted A and D."""
import argparse
import json
import os
from pathlib import Path
import shutil
import wave
import numpy as np
from voice_m87_cascade_abc import replay, read_pcm, SCENES
from voice_m88_compact import CompactStream, SPECS
from voice_m88_profile import profiled

def run(source,alignment,baseline,out):
    from voice_m6_physical_event_align import read_capture,digest
    from voice_m6_physical_click_ab import (
        SOURCE_MIC_SHA,SOURCE_EVENTS_SHA,SOURCE_MANIFEST_SHA,
        ALIGN_REPORT_SHA,validate_alignment,wav_write,phase_bounds)
    os.umask(0o077)
    if any(p.is_symlink() for p in (source,alignment,baseline,out)):
        raise ValueError('linked input or output')
    source,alignment,baseline=(p.resolve(strict=True) for p in (source,alignment,baseline))
    out=out.absolute()
    if (source.name!='M6-physical-events-001' or source.parent.name!='voice-aec'
            or source.parent.parent.name!='.audit'
            or alignment.parent.parent!=source.parent or baseline.parent!=source.parent
            or baseline.name!='M8-strong-listening-001'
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
    report_path=baseline/'report.json'
    report_sha=digest(report_path)
    old=json.loads(report_path.read_text(encoding='utf-8'))
    if (old.get('schema')!='cuewire-M8.7g-strong-listening-v1'
            or old.get('profile')!='strong' or old.get('attack_gain')!=1.125 or old.get('tail_gain')!=.75
            or old.get('source_mic_sha256')!=SOURCE_MIC_SHA
            or old.get('source_alignment_sha256')!=ALIGN_REPORT_SHA
            or old.get('common_gain')!=1.0):
        raise ValueError('wrong baseline report')
    expected={f'{scene}/{name}' for scene in SCENES for name in ('A_original.wav','B_engine_hybrid.wav','C_engine_cascade.wav','D_engine_strong.wav')}
    hashes=old['file_sha256']
    if set(hashes)!=expected: raise ValueError('unexpected baseline file inventory')
    sum_path=baseline/'SHA256SUMS'
    sum_sha=digest(sum_path); recorded={}
    for line in sum_path.read_text(encoding='utf-8').splitlines():
        sha,sep,name=line.partition('  ')
        if not sep or name in recorded: raise ValueError('invalid baseline SHA256SUMS')
        recorded[name]=sha
    if recorded!={**hashes,'report.json':report_sha}:
        raise ValueError('baseline manifest mismatch')
    pins.update({baseline/name:sha for name,sha in hashes.items()})
    pins.update({report_path:report_sha,sum_path:sum_sha})
    check()
    raw=np.rint(mic*32768.).astype('<i2')
    by={p['phase']:p for p in manifest['phases']}; bounds={}; old_pcm={}
    for label,phase in SCENES.items():
        a,b=phase_bounds(by[phase],manifest['session_start_monotonic_ns'],len(raw))
        bounds[label]=(a,b)
        folder=baseline/label
        if folder.is_symlink(): raise ValueError('linked baseline scene')
        aa=read_pcm(folder/'A_original.wav'); bb=read_pcm(folder/'D_engine_strong.wav')
        if not np.array_equal(aa,raw[a:b]) or len(bb)!=len(aa):
            raise ValueError('baseline source PCM mismatch')
        old_pcm[label]=bb
    timing={}
    result,stats=replay(raw,events,offsets,manifest['session_start_monotonic_ns'],profile='strong',stream_type=profiled(CompactStream,timing))
    stats['peak_reference_samples_per_branch']=stats.pop('peak_residual_queue')
    stats['peak_finalized_weight_queue']=stats.pop('peak_weight_tap')
    stats['base_samples_outside_residual_range']=stats.pop('unsafe_analysis_samples')
    check()
    report={'schema':'cuewire-M8.8d-compact-listening-v1','source_mic_sha256':SOURCE_MIC_SHA,
        'source_alignment_sha256':ALIGN_REPORT_SHA,'baseline_report_sha256':report_sha,
        'common_gain':1.0,'profile':'strong','attack_gain':1.125,'tail_gain':.75,'candidate_legacy_C005':False,'live_ready':False,
        'independent_physical_holdout':False,'equivalent_to_D':False,'spectral_specs':SPECS,'timing':timing,'stats':stats,'scenes':{},'file_sha256':{}}
    out.mkdir(mode=0o700)
    for label,(a,b) in bounds.items():
        folder=out/label; folder.mkdir(mode=0o700)
        for name in ('A_original.wav','D_engine_strong.wav'):
            dest=folder/name
            with (baseline/label/name).open('rb') as src,dest.open('xb') as dst: shutil.copyfileobj(src,dst)
            if digest(dest)!=hashes[f'{label}/{name}']: raise RuntimeError('copied A/D differs')
            report['file_sha256'][f'{label}/{name}']=digest(dest)
        c=folder/'E_engine_compact.wav'; wav_write(c,result[a:b])
        report['file_sha256'][f'{label}/{c.name}']=digest(c)
        report['scenes'][label]={'samples':b-a,
            'changed_vs_A':int(np.count_nonzero(result[a:b]!=raw[a:b])),
            'changed_vs_D':int(np.count_nonzero(result[a:b]!=old_pcm[label]))}
    check()
    path=out/'report.json'
    path.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    sums={**report['file_sha256'],path.name:digest(path)}
    (out/'SHA256SUMS').write_text(''.join(f'{v}  {k}\n' for k,v in sorted(sums.items())),encoding='utf-8')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('capture','alignment','baseline','out'): p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(run(a.capture,a.alignment,a.baseline,a.out),indent=2,sort_keys=True))
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,wave.Error) as e:
        p.exit(1,'ERROR: '+str(e)+'\n')
