import sys
from pathlib import Path
import unittest
import numpy as np
from scipy import signal, ndimage
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m87_scheduler import BaseStream, smooth_weight, FRONT_CAP, FRAME
from voice_m87_base_mix import CAPACITY, frame_policy
from voice_m87_event_mask import EventMaskStream
from voice_m87_transient import TransientStream
from voice_m86_periodicity import PeriodicityStream
from voice_m86_broadband import BroadbandStream
from voice_m86_fusion import PRE

ORIGIN=10**18


def event(n,kind='keyboard_press'):
    return {'kind':kind,'t_monotonic_ns':ORIGIN+(n*10**9+24000)//48000}


def fixture(n=24017):
    x=.05*np.sin(2*np.pi*173*np.arange(n)/48000)
    for i in (9600,15000):
        if i<n: x[i]+=.5
    return np.rint(x*32768).astype('<i2')


def replay(raw, sizes, events=(), seal=True):
    s=BaseStream(ORIGIN); out=[]; i=j=0
    # This helper is intentionally limited to one sealed horizon.
    if seal: s.advance(len(raw)+PRE,list(events))
    while i<len(raw):
        end=min(i+sizes[j%len(sizes)],len(raw))
        out.extend(s.push(raw[i:end])); i,j=end,j+1
    out.extend(s.finish())
    offset=0
    for a,pcm in out:
        assert a==offset and pcm.dtype==np.dtype('<i2')
        assert len(pcm)==min(512,len(raw)-offset)
        offset+=len(pcm)
    assert offset==len(raw)
    return np.concatenate([x for _,x in out]) if out else raw.copy(),s


def independent_reference(raw, events):
    x=raw.astype(np.float64)/32768.
    n=len(raw); complete=n//FRAME*FRAME
    p,b,d=PeriodicityStream(),BroadbandStream(),TransientStream()
    m=EventMaskStream(ORIGIN); m.advance(n+PRE,list(events))
    rows={}; broad={}; blocks=[]
    for i in range(0,complete,137):
        block=x[i:min(i+137,complete)]
        rows.update((r.end_sample,r) for r in p.push(block))
        broad.update((r.end_sample,r) for r in b.push(block))
        for r in d.push(block): blocks.extend(m.push(r))
    blocks.extend(m.finish()); p.finish(); b.finish(); d.finish()
    masks=np.concatenate([r.mask for r in blocks])
    gains=[frame_policy(end,rows.get(end),broad[end]).gain for end in range(FRAME,complete+1,FRAME)]
    weights=np.zeros(n)
    # Scalar expression independently evaluates the two bounded ramps.
    for j,g in enumerate(gains):
        prev=gains[j-1] if j else 0.
        nxt=gains[j+1] if j+1<len(gains) else 0.
        for k in range(FRAME):
            t=k/(FRAME-1)
            weights[j*FRAME+k]=masks[j*FRAME+k]*max(0.,min(g,prev+(g-prev)*t,nxt+(g-nxt)*(1.-t)))
    # Frozen HPSS math, independent full-buffer STFT/ISTFT.
    f,_,z=signal.stft(x.astype(np.float32),fs=48000,window='hann',nperseg=2048,noverlap=1792,boundary='zeros',padded=True)
    amp=np.abs(z); h=ndimage.median_filter(amp,size=(1,19),mode='reflect'); q=ndimage.median_filter(amp,size=(21,1),mode='reflect')
    pe=q*q; he=h*h
    band=np.clip((f-650)/800,0,1)**2; band*=np.clip((13500-f)/2000,0,1)
    _,ref=signal.istft(z*((pe/(pe+he+1e-13))*band[:,None]).astype(np.float32),fs=48000,window='hann',nperseg=2048,noverlap=1792,input_onesided=True,boundary=True)
    result=np.rint(raw.astype(float)-32768.*(weights*ref[:n].astype(float))).astype('<i2')
    return result,weights


class SchedulerTests(unittest.TestCase):
    def test_reference_and_fragmentation(self):
        raw=fixture(); events=[event(9600),event(15000)]
        expected,w=independent_reference(raw,events)
        self.assertTrue(np.any(w)); self.assertTrue(np.any(expected!=raw))
        for sizes in ((512,), (137,), (1,), (1,127,511,33)):
            y,s=replay(raw,sizes,events)
            np.testing.assert_array_equal(y,expected)
            np.testing.assert_array_equal(y[w==0],raw[w==0])
            self.assertEqual(s.nonzero_weights,np.count_nonzero(w))
            self.assertLessEqual(s.high_water_front,FRONT_CAP)
            self.assertLessEqual(s._mix.high_water,CAPACITY)
            self.assertEqual(s._mix.overflow_bypassed,0)

    def test_dry_and_unknown(self):
        raw=fixture()
        for events,seal in (([],True),([event(9600,'mouse_press')],True),([],False)):
            y,s=replay(raw,(137,),events,seal)
            np.testing.assert_array_equal(y,raw); self.assertEqual(s.nonzero_weights,0)

    def test_schedule_prefix_and_late_event(self):
        raw=fixture(); s=BaseStream(ORIGIN); s.advance(24000,[event(9600)])
        for i in range(0,6479,512): self.assertEqual(s.push(raw[i:min(i+512,6479)]),[])
        out=s.push(raw[6479:6480]); self.assertEqual(len(out),1)
        self.assertEqual((out[0][0],len(out[0][1])),(0,512))
        original=out[0][1].copy()
        with self.assertRaises(ValueError): s.advance(24001,[event(100)])
        raw[6480:]*=-1
        for i in range(6480,len(raw),512): s.push(raw[i:i+512])
        s.finish(); np.testing.assert_array_equal(out[0][1],original)
        expected,_=replay(raw,(137,),[event(9600)])
        np.testing.assert_array_equal(original,expected[:512])

    def test_corrected_prefix_and_incremental_watermark(self):
        raw=fixture(); events=[event(9600),event(15000)]
        s=BaseStream(ORIGIN); out=[]; idx=0; limit=16800
        for i in range(0,limit,137):
            end=min(i+137,limit); begin=idx
            while idx<len(events) and (9600,15000)[idx]<end+PRE: idx+=1
            s.advance(end+PRE,events[begin:idx]); out.extend(s.push(raw[i:end]))
        prefix=np.concatenate([x for _,x in out]); self.assertTrue(np.any(prefix!=raw[:len(prefix)]))
        altered=raw.copy(); altered[limit:]*=-1
        for i in range(limit,len(raw),137):
            end=min(i+137,len(raw)); s.advance(end+PRE,[]); out.extend(s.push(altered[i:end]))
        out.extend(s.finish()); expected,_=replay(altered,(512,),events)
        np.testing.assert_array_equal(prefix,expected[:len(prefix)])
        np.testing.assert_array_equal(np.concatenate([x for _,x in out]),expected)

    def test_short_and_partial_eof(self):
        for n in (0,1,239,240,2047,2048,2049,6479,6480,6481):
            raw=fixture(n); y,s=replay(raw,(137,))
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.emitted,n)
            self.assertFalse(s._frames or s._mask_parts or len(s._pending))
            self.assertIsNone(s._waiting)

    def test_smoothing_caps(self):
        m=np.linspace(0,1,FRAME)
        for a in (0.,.25,.5):
            for b in (0.,.25,.5):
                for c in (0.,.25,.5):
                    w=smooth_weight(m,a,b,c)
                    self.assertTrue(np.all((w>=0)&(w<=m*b)))
                    self.assertEqual(w[-1],min(b,c))
        m[:30]=0
        self.assertFalse(smooth_weight(m,0.,.5,0.)[:30].any())

    def test_long_bounded_queue_and_invalid_input(self):
        s=BaseStream(ORIGIN); raw=fixture(96017); out=[]
        with self.assertRaises(ValueError): s.push(np.zeros(512))
        with self.assertRaises(ValueError): s.push(np.array([-32768],dtype='<i2'))
        self.assertEqual(s.received,0)
        for i in range(0,len(raw),512):
            end=min(i+512,len(raw)); s.advance(end+PRE,[]); out.extend(s.push(raw[i:end]))
        out.extend(s.finish())
        np.testing.assert_array_equal(np.concatenate([x for _,x in out]),raw)
        self.assertLessEqual(s.high_water_front,FRONT_CAP)
        self.assertLessEqual(s._mix.high_water,CAPACITY)
        with self.assertRaises(RuntimeError): s.finish()
        with self.assertRaises(RuntimeError): s.push(raw[:1])
        with self.assertRaises(RuntimeError): s.advance(len(raw)+PRE+1,[])

if __name__=='__main__': unittest.main()
