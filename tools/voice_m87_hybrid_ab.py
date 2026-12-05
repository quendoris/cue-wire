#!/usr/bin/env python3
"""M8.7a: private hybrid offline A/B; no capture or live routing."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import time
import numpy as np
from scipy.ndimage import distance_transform_edt

from voice_m85_incremental_stream import IncrementalStream
from voice_m86_periodicity import PeriodicityStream
from voice_m86_broadband import BroadbandStream
from voice_m86_fusion import Fusion, sample_anchor, FRAME, PRE, KINDS
from voice_m6_percussive_hpss import add_event_limited_reference
from voice_m6_residual_comb import keyboard_event_gate, add_keyboard_only_corrections


def spectral(kind, x, chunk, guards=None):
    s = IncrementalStream(kind)
    parts = []
    for i in range(0, len(x), chunk):
        j = min(i+chunk, len(x))
        rows = None if guards is None else guards[s._ceil(i):s._ceil(j)]
        parts.extend(s.push(x[i:j], rows))
    parts.extend(s.finish(None if guards is None else guards[-1:]))
    cursor = 0
    for start, y in parts:
        if start != cursor:
            raise RuntimeError('noncontiguous spectral output')
        cursor += len(y)
    if cursor != len(x):
        raise RuntimeError('spectral output length mismatch')
    return np.concatenate([y for _, y in parts])


def protection(mic, events, offsets, origin, chunk):
    if set(offsets) != set(KINDS) or any(type(v) is not int for v in offsets.values()):
        raise ValueError('invalid calibrated offsets')
    corrected = []
    for e in events:
        if set(e) != {'kind','t_monotonic_ns'} or e['kind'] not in KINDS or type(e['t_monotonic_ns']) is not int:
            raise ValueError('invalid anonymous event')
        t = e['t_monotonic_ns']-offsets[e['kind']]*1000000
        anchor = sample_anchor(t, origin)
        if anchor < 0:
            raise ValueError('negative calibrated anchor unsupported')
        corrected.append((anchor, {'kind':e['kind'],'t_monotonic_ns':t}))
    corrected.sort(key=lambda e:e[0])
    p, b = PeriodicityStream(), BroadbandStream()
    periodic, broadband = {}, {}
    for i in range(0,len(mic),chunk):
        periodic.update((r.end_sample,r) for r in p.push(mic[i:i+chunk]))
        broadband.update((r.end_sample,r) for r in b.push(mic[i:i+chunk]))
    p.finish(); b.finish()
    s = Fusion(origin)
    allowed = np.zeros(len(mic), dtype=bool)
    counts = {}
    idx = 0
    for end in range(FRAME,len(mic)+1,FRAME):
        w = end+PRE
        begin = idx
        while idx<len(corrected) and corrected[idx][0]<w:
            idx += 1
        s.advance(w,[e for _,e in corrected[begin:idx]])
        pr, br = periodic.get(end), broadband.get(end)
        d = s.resolve(pr,br)
        counts[d.event_status] = counts.get(d.event_status,0)+1
        # Conservative residual-only rule. Negative/missing periodicity
        # never grants permission. Broadband hold vetoes extra correction.
        if (d.event_status in ('keyboard','mixed') and d.protection=='protect'
                and pr is not None and pr.periodic and br is not None and not br.held):
            allowed[d.start:d.end] = True
    s.finish()
    # Guard rows on the global Tail STFT grid. Latest evidence available
    # no later than center; missing/negative pitch protects lower bins.
    g = np.zeros(((len(mic)+255)//256+1,3), dtype=np.float64)
    g[:,2] = 1.
    for j in range(len(g)):
        row = periodic.get(min(j*256,len(mic))//FRAME*FRAME)
        if row is not None and row.periodic:
            g[j,:2] = (row.pitch_hz,1.)
    return allowed,g,counts


def process(mic,raw,c005,mask,old_guard,events,offsets,origin,chunk=512):
    if type(chunk) is not int or not 1<=chunk<=512:
        raise ValueError('invalid chunk')
    if raw.dtype!=np.dtype('<i2') or not np.array_equal(mic,raw.astype(np.float64)/32768.):
        raise ValueError('raw and mic differ')
    hp = spectral('hpss',mic,chunk)
    c006 = add_event_limited_reference(raw,c005,hp,mask,old_guard)['C_006_percussive_strong']
    allowed, guards, counts = protection(mic,events,offsets,origin,chunk)
    gate = keyboard_event_gate(mask,events,offsets,origin)
    # Smooth only INSIDE the allowed support; never extend it.
    support = allowed & (gate>0)
    distance = distance_transform_edt(np.pad(support,(1,1)))[1:-1]
    gate = gate.astype(np.float64)*np.minimum(1.,distance/240.)
    base = c006.astype(np.float64)/32768.
    attack = spectral('attack',base,chunk)
    tail = spectral('tail',base,chunk,guards)
    result = add_keyboard_only_corrections(c006,gate,attack,tail)['C_007_attack_and_tail']
    if not np.array_equal(result[mask==0],raw[mask==0]):
        raise RuntimeError('raw PCM changed outside frozen event mask')
    if not np.array_equal(result[gate==0],c006[gate==0]):
        raise RuntimeError('C006 changed outside residual permission')
    return result,c006,gate,{
        'event_frame_counts':counts,
        'residual_allowed_samples':int(np.count_nonzero(gate)),
        'residual_changed_samples':int(np.count_nonzero(result!=c006)),
        'total_changed_samples':int(np.count_nonzero(result!=raw)),
    }


def run(source, alignment, out):
    from voice_m6_physical_event_align import read_capture,digest
    from voice_m6_physical_click_ab import (
        SOURCE_MIC_SHA,SOURCE_EVENTS_SHA,SOURCE_MANIFEST_SHA,
        ALIGN_REPORT_SHA,validate_alignment,wav_write,phase_bounds)
    from voice_m6_physical_tail_ab import envelope,BAND,calibrate_tails
    from voice_m6_physical_vowel_ab import make_vowel_tracks
    os.umask(0o077)
    if source.is_symlink() or alignment.is_symlink() or out.is_symlink():
        raise ValueError('symlink evidence or output')
    source=source.resolve(strict=True)
    alignment=alignment.resolve(strict=True)
    out=out.absolute()
    if (source.name!='M6-physical-events-001' or source.parent.name!='voice-aec'
            or source.parent.parent.name!='.audit' or alignment.parent.parent!=source.parent
            or out.parent.resolve(strict=True)!=source.parent or out.exists()):
        raise ValueError('expected pinned private source and new sibling output')
    manifest,mic,events=read_capture(source)
    pins={source/'microphone.wav':SOURCE_MIC_SHA,source/'anonymous-events.jsonl':SOURCE_EVENTS_SHA,
          source/'manifest.json':SOURCE_MANIFEST_SHA,alignment:ALIGN_REPORT_SHA}
    def check():
        for path,sha in pins.items():
            if digest(path)!=sha: raise ValueError('pinned evidence mismatch: '+path.name)
    check()
    offsets=validate_alignment(source,alignment,manifest)
    _,energy=envelope(mic,BAND)
    caps,_=calibrate_tails(manifest,events,offsets,energy)
    old,raw,mask,guard,_,_=make_vowel_tracks(mic,manifest,events,offsets,caps)
    start=time.perf_counter()
    result,c006,gate,stats=process(mic,raw,old['C_005_vowel_soft'],mask,guard,events,offsets,
                                  manifest['session_start_monotonic_ns'])
    stats['hybrid_replay_compute_seconds']=time.perf_counter()-start
    report={'schema':'cuewire-M8.7a-hybrid-listening-v1','source_mic_sha256':SOURCE_MIC_SHA,
        'source_alignment_sha256':ALIGN_REPORT_SHA,'legacy_offline_C005_and_masks':True,
        'live_ready':False,'independent_physical_holdout':False,'common_gain':1.0,
        'stats':stats,'scenes':{},'file_sha256':{}}
    scenes={'R2_keyboard_isolated':'keyboard_isolated','R4_voice_only_holdout':'voice_only_holdout',
            'R5_voice_clicks_holdout':'voice_clicks_holdout'}
    bounds={}
    by={p['phase']:p for p in manifest['phases']}
    for label,phase in scenes.items():
        a,z=phase_bounds(by[phase],manifest['session_start_monotonic_ns'],len(raw))
        bounds[label]=(a,z)
        report['scenes'][label]={'samples':z-a,
            'changed_vs_raw':int(np.count_nonzero(result[a:z]!=raw[a:z])),
            'changed_vs_C006':int(np.count_nonzero(result[a:z]!=c006[a:z])),
            'residual_allowed_samples':int(np.count_nonzero(gate[a:z]))}
    check()
    out.mkdir(mode=0o700)
    for label,(a,z) in bounds.items():
        folder=out/label; folder.mkdir(mode=0o700)
        for name,pcm in (('A_original.wav',raw),('B_engine_hybrid.wav',result)):
            path=folder/name; wav_write(path,pcm[a:z])
            report['file_sha256'][str(path.relative_to(out))]=digest(path)
    path=out/'report.json'
    path.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    sums={**report['file_sha256'],path.name:digest(path)}
    (out/'SHA256SUMS').write_text(''.join(f'{v}  {k}\n' for k,v in sorted(sums.items())),encoding='utf-8')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('capture','alignment','out'):
        p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(run(a.capture,a.alignment,a.out),indent=2,sort_keys=True))
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as e:
        p.exit(1,'ERROR: '+str(e)+'\n')
