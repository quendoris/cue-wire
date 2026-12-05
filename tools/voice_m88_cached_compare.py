#!/usr/bin/env python3
"""M8.8c private full-recording exact equivalence and timing audit; no WAV export."""
import argparse
import json
import os
from pathlib import Path
import numpy as np
from voice_m87_cascade_abc import replay, read_pcm, SCENES
from voice_m88_ready import ReadyCascadeStream
from voice_m88_cached import CachedCascadeStream
from voice_m88_profile import profiled


def run(source, alignment, accepted, out):
    from voice_m6_physical_event_align import read_capture, digest
    from voice_m6_physical_click_ab import (
        SOURCE_MIC_SHA, SOURCE_EVENTS_SHA, SOURCE_MANIFEST_SHA,
        ALIGN_REPORT_SHA, validate_alignment, phase_bounds)
    os.umask(0o077)
    if any(p.is_symlink() for p in (source,alignment,accepted,out)):
        raise ValueError('linked input or output')
    source,alignment,accepted=(p.resolve(strict=True) for p in (source,alignment,accepted))
    out=out.absolute()
    if (source.name!='M6-physical-events-001' or source.parent.name!='voice-aec'
            or source.parent.parent.name!='.audit' or alignment.parent.parent!=source.parent
            or accepted.parent!=source.parent or accepted.name!='M8-strong-listening-001'
            or out.parent.resolve(strict=True)!=source.parent or out.exists()):
        raise ValueError('expected pinned private inputs and new sibling output')
    manifest,mic,events=read_capture(source)
    pins={source/'microphone.wav':SOURCE_MIC_SHA,source/'anonymous-events.jsonl':SOURCE_EVENTS_SHA,
          source/'manifest.json':SOURCE_MANIFEST_SHA,alignment:ALIGN_REPORT_SHA}
    report_path=accepted/'report.json'
    sum_path=accepted/'SHA256SUMS'
    pins[report_path]=digest(report_path); pins[sum_path]=digest(sum_path)
    old=json.loads(report_path.read_text(encoding='utf-8'))
    if (old.get('schema')!='cuewire-M8.7g-strong-listening-v1'
            or old.get('source_mic_sha256')!=SOURCE_MIC_SHA
            or old.get('source_alignment_sha256')!=ALIGN_REPORT_SHA
            or old.get('profile')!='strong' or old.get('common_gain')!=1.0
            or old.get('attack_gain')!=1.125 or old.get('tail_gain')!=.75):
        raise ValueError('wrong accepted strong report')
    names={f'{scene}/{name}' for scene in SCENES for name in
           ('A_original.wav','B_engine_hybrid.wav','C_engine_cascade.wav','D_engine_strong.wav')}
    hashes=old['file_sha256']; recorded={}
    if set(hashes)!=names: raise ValueError('unexpected accepted inventory')
    for line in sum_path.read_text(encoding='utf-8').splitlines():
        sha,sep,name=line.partition('  ')
        if not sep or name in recorded: raise ValueError('invalid accepted SHA256SUMS')
        recorded[name]=sha
    if recorded!={**hashes,'report.json':pins[report_path]}:
        raise ValueError('accepted manifest mismatch')
    for name,sha in hashes.items():
        p=accepted/name
        if p.parent.is_symlink(): raise ValueError('linked scene')
        pins[p]=sha
    def check():
        for path,sha in pins.items():
            if digest(path)!=sha: raise ValueError('source digest mismatch: '+path.name)
    check()
    offsets=validate_alignment(source,alignment,manifest)
    raw=np.rint(mic*32768.).astype('<i2')
    origin=manifest['session_start_monotonic_ns']
    ready_timing={}; cached_timing={}
    a,old_stats=replay(raw,events,offsets,origin,profile='strong',stream_type=profiled(ReadyCascadeStream,ready_timing))
    b,new_stats=replay(raw,events,offsets,origin,profile='strong',stream_type=profiled(CachedCascadeStream,cached_timing))
    delta=b.astype(np.int32)-a.astype(np.int32)
    changed=int(np.count_nonzero(delta)); max_lsb=int(np.max(np.abs(delta)))
    if changed: raise RuntimeError(f'full PCM mismatch: {changed} samples, max {max_lsb} LSB')
    for key in ('base_nonzero_weights','base_overflow_bypassed','residual_changed_samples',
                'residual_overflow_bypassed','unsafe_analysis_samples','changed_vs_raw'):
        if old_stats[key]!=new_stats[key]: raise RuntimeError('statistic mismatch: '+key)
    by={p['phase']:p for p in manifest['phases']}
    scenes={}
    for label,phase in SCENES.items():
        lo,hi=phase_bounds(by[phase],origin,len(raw))
        prior=read_pcm(accepted/label/'D_engine_strong.wav')
        if not np.array_equal(prior,b[lo:hi]):
            raise RuntimeError('accepted D PCM mismatch: '+label)
        scenes[label]={'samples':hi-lo,'exact_accepted_D':True}
    check()
    result={'schema':'cuewire-M8.8c-cached-profile-v1',
        'samples':len(raw),'changed_samples':changed,'max_abs_delta_lsb':max_lsb,
        'exact_accepted_D_scenes':scenes,'ready':old_stats,'cached':new_stats,
        'ready_timing':ready_timing,'cached_timing':cached_timing,
        'source_mic_sha256':SOURCE_MIC_SHA,'source_alignment_sha256':ALIGN_REPORT_SHA,
        'accepted_report_sha256':pins[report_path],
        'first_output_sample_model_ready':9600,'first_output_sample_model_cached':9600,
        'live_ready':False}
    out.mkdir(mode=0o700)
    path=out/'report.json'
    path.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    (out/'SHA256SUMS').write_text(f'{digest(path)}  report.json\n',encoding='utf-8')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('capture','alignment','accepted','out'): p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(run(a.capture,a.alignment,a.accepted,a.out),indent=2,sort_keys=True))
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
        p.exit(1,'ERROR: '+str(exc)+'\n')
