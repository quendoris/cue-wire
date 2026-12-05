#!/usr/bin/env python3
"""M8.9e paced PCM and virtual playout audit; no devices or WAV export."""
import argparse
import json
import os
from pathlib import Path
import numpy as np
from voice_m87_cascade_abc import replay, read_pcm, SCENES
from voice_m88_compact import CompactStream
from voice_m89_paced import paced
from voice_m89_playout import simulate
from voice_m89_shared import SharedCompactStream
from voice_m89_fixed import FixedCompactStream
from voice_m89_sparse import SparseCompactStream
from voice_m86_fusion import KINDS, sample_anchor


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
            or accepted.parent!=source.parent or accepted.name!='M8-compact-listening-001'
            or out.parent.resolve(strict=True)!=source.parent or out.exists()):
        raise ValueError('expected pinned private inputs and new sibling output')
    manifest,mic,events=read_capture(source)
    pins={source/'microphone.wav':SOURCE_MIC_SHA,source/'anonymous-events.jsonl':SOURCE_EVENTS_SHA,
          source/'manifest.json':SOURCE_MANIFEST_SHA,alignment:ALIGN_REPORT_SHA}
    report_path=accepted/'report.json'
    sum_path=accepted/'SHA256SUMS'
    pins[report_path]=digest(report_path); pins[sum_path]=digest(sum_path)
    old=json.loads(report_path.read_text(encoding='utf-8'))
    if (old.get('schema')!='cuewire-M8.8d-compact-listening-v1'
            or old.get('source_mic_sha256')!=SOURCE_MIC_SHA
            or old.get('source_alignment_sha256')!=ALIGN_REPORT_SHA
            or old.get('profile')!='strong' or old.get('common_gain')!=1.0
            or old.get('attack_gain')!=1.125 or old.get('tail_gain')!=.75):
        raise ValueError('wrong accepted strong report')
    names={f'{scene}/{name}' for scene in SCENES for name in
           ('A_original.wav','D_engine_strong.wav','E_engine_compact.wav')}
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
    if set(offsets)!=set(KINDS) or any(type(v) is not int for v in offsets.values()):
        raise ValueError('invalid calibrated offsets')
    aligned=[]
    for e in events:
        if type(e) is not dict or set(e)!={'kind','t_monotonic_ns'} or e['kind'] not in KINDS or type(e['t_monotonic_ns']) is not int:
            raise ValueError('invalid anonymous event')
        t=e['t_monotonic_ns']-offsets[e['kind']]*1000000
        aligned.append((sample_anchor(t,origin),{'kind':e['kind'],'t_monotonic_ns':t}))
    aligned.sort(key=lambda z:z[0])
    def stats(stream,pcm):
        return {'base_nonzero_weights':stream.nonzero_weights,
            'base_overflow_bypassed':stream._mix.overflow_bypassed,
            'residual_changed_samples':stream.residual_changed,
            'residual_overflow_bypassed':stream.overflow_bypassed,
            'unsafe_analysis_samples':stream.unsafe_analysis,
            'changed_vs_raw':int(np.count_nonzero(pcm!=raw))}
    original=FixedCompactStream(origin,profile='strong')
    a,old_timing=paced(raw,original,aligned)
    old_stats=stats(original,a)
    stream=SparseCompactStream(origin,profile='strong')
    trace=[]
    b,timing=paced(raw,stream,aligned,observer=lambda a,n,t:trace.append((a,n,t)))
    new_stats=stats(stream,b)
    total=(len(raw)+127)//128+1
    if original.shared.produced != total or stream.spectrum.analysis_count>2*total or stream.spectrum.synthesis_count>3*total:
        raise RuntimeError('unexpected analysis count')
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
        prior=read_pcm(accepted/label/'E_engine_compact.wav')
        if not np.array_equal(prior,b[lo:hi]):
            raise RuntimeError('accepted E PCM mismatch: '+label)
        scenes[label]={'samples':hi-lo,'exact_accepted_E':True}
    playout={str(ms):simulate(raw,b,trace,budget_ms=ms) for ms in (60,80,100,120)}
    stress=simulate(raw,b,trace,budget_ms=80,stall_every=257,stall_ms=100)
    if not stress['dry_blocks'] or not stress['wet_blocks']:
        raise RuntimeError('stress must exercise fallback and recovery')
    check()
    result={'schema':'cuewire-M8.9e-playout-v1',
        'samples':len(raw),'changed_samples':changed,'max_abs_delta_lsb':max_lsb,
        'exact_accepted_E_scenes':scenes,'fixed_stats':old_stats,'sparse_stats':new_stats,
        'fixed_timing':old_timing,'sparse_timing':timing,
        'fixed_analysis_calls':2*total,'fixed_synthesis_calls':3*total,
        'sparse_analysis_calls':stream.spectrum.analysis_count,
        'sparse_synthesis_calls':stream.spectrum.synthesis_count,
        'dry_tiles':stream.dry_tiles,'active_tiles':stream.active_tiles,
        'raw_history_peak_samples':stream.spectrum.raw_peak,
        'spectral_cache_peak_entries':stream.spectrum.cache_peak,
        'pitch_history_peak_rows':stream.spectrum.pitch_peak,
        'source_mic_sha256':SOURCE_MIC_SHA,'source_alignment_sha256':ALIGN_REPORT_SHA,
        'accepted_report_sha256':pins[report_path],
        'simulated_event_acquisition':True,'actual_audio_transport':False,
        'virtual_playout':playout,'virtual_stress':stress,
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
