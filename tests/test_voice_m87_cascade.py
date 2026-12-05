import sys
from pathlib import Path
import unittest
import numpy as np
from scipy import signal, ndimage
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m87_cascade import CascadeStream, analysis_input, ATTACK_GAIN, TAIL_GAIN, TAP_CAP, RESIDUAL_CAP
from voice_m86_periodicity import PeriodicityStream
from voice_m86_fusion import PRE
from test_voice_m87_scheduler import fixture, event, ORIGIN, independent_reference


def replay(raw,sizes,events=(),seal=True):
    s=CascadeStream(ORIGIN); out=[]; i=j=0; first=None
    if seal: s.advance(len(raw)+PRE,list(events))
    while i<len(raw):
        end=min(i+sizes[j%len(sizes)],len(raw))
        block=s.push(raw[i:end]); out.extend(block)
        if block and first is None: first=end
        i,j=end,j+1
    out.extend(s.finish()); cursor=0
    for a,x in out:
        assert a==cursor and len(x)==min(512,len(raw)-a) and x.dtype==np.dtype('<i2')
        cursor+=len(x)
    assert cursor==len(raw)
    return np.concatenate([x for _,x in out]) if out else raw.copy(),s,first


def reference(raw,events):
    base,w=independent_reference(raw,events)
    x,w,_=analysis_input(base,w)
    p=PeriodicityStream(); rows={}; complete=len(raw)//240*240
    for i in range(0,complete,137):
        rows.update((r.end_sample,r) for r in p.push(raw[i:min(i+137,complete)].astype(float)/32768.))
    p.finish()
    refs=[]
    for window,hop,tm,fm in ((512,128,25,19),(2048,256,27,21)):
        f,_,z=signal.stft(x.astype(np.float32),fs=48000,window='hann',nperseg=window,noverlap=window-hop,boundary='zeros',padded=True)
        amp=np.abs(z); h=ndimage.median_filter(amp,size=(1,tm),mode='reflect'); q=ndimage.median_filter(amp,size=(fm,1),mode='reflect')
        ratio=q**2/(q**2+h**2+1e-13)
        if window==512:
            band=np.clip((f-1000)/1000,0,1)**2; band*=np.clip((14000-f)/2000,0,1)
            soft=ratio*band[:,None]
        else:
            band=np.clip((f-900)/950,0,1)**2; band*=np.clip((13000-f)/2000,0,1)
            safe=[]
            for j in range(z.shape[1]):
                r=rows.get(min(j*hop,complete)//240*240)
                if r is not None and r.periodic:
                    pitch=r.pitch_hz; safe.append(1.-np.exp(-.5*(np.abs(f-np.rint(f/pitch)*pitch)/35.)**2))
                else: safe.append(np.where(f<4200,0.,1.))
            soft=(.35+.30*ratio)*np.stack(safe,axis=1)*band[:,None]
        _,v=signal.istft(z*soft.astype(np.float32),fs=48000,window='hann',nperseg=window,noverlap=window-hop,input_onesided=True,boundary=True)
        refs.append(v[:len(x)].astype(float))
    y=np.rint(base.astype(float)-32768.*(w*(ATTACK_GAIN*refs[0]+TAIL_GAIN*refs[1])))
    return y.astype('<i2'),base,w


class CascadeTests(unittest.TestCase):
    def test_exact_reference_and_fragmentation(self):
        raw=fixture(); events=[event(9600),event(15000)]
        expected,base,w=reference(raw,events)
        self.assertTrue(np.any(expected!=base))
        for sizes in ((512,), (137,), (1,), (1,127,511,33)):
            y,s,_=replay(raw,sizes,events)
            np.testing.assert_array_equal(y,expected)
            np.testing.assert_array_equal(y[w==0],raw[w==0])
            self.assertEqual(s.residual_changed,np.count_nonzero(y!=base))
            self.assertLessEqual(s.high_water,RESIDUAL_CAP)
            self.assertLessEqual(s.base.weight_high,TAP_CAP)
            self.assertFalse(s._queue or s._attacks or s.base.pitch or len(s.base.weights))

    def test_first_output_and_short_eof(self):
        for n in (0,1,239,2047,2048,2049,5887,12000,12288,24017):
            raw=fixture(n); y,s,first=replay(raw,(1 if n==24017 else 512,))
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.emitted,n)
            if n==24017: self.assertEqual(first,12000)

    def test_mouse_and_unsealed_bypass(self):
        raw=fixture()
        for events,seal in (([event(9600,'mouse_release')],True),([],False)):
            y,s,_=replay(raw,(137,),events,seal)
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.residual_changed,0)

    def test_corrected_prefix_and_rolling_watermark(self):
        raw=fixture(40001); events=[event(9600),event(15000)]
        s=CascadeStream(ORIGIN); out=[]; idx=0; limit=28000
        for i in range(0,limit,137):
            end=min(i+137,limit); begin=idx
            while idx<len(events) and (9600,15000)[idx]<end+PRE: idx+=1
            s.advance(end+PRE,events[begin:idx]); out.extend(s.push(raw[i:end]))
        prefix=np.concatenate([x for _,x in out]); self.assertTrue(np.any(prefix!=raw[:len(prefix)]))
        raw[limit:]*=-1
        for i in range(limit,len(raw),137):
            end=min(i+137,len(raw)); s.advance(end+PRE,[]); out.extend(s.push(raw[i:end]))
        out.extend(s.finish()); expected,_,_=replay(raw,(512,),events)
        np.testing.assert_array_equal(prefix,expected[:len(prefix)])
        np.testing.assert_array_equal(np.concatenate([x for _,x in out]),expected)

    def test_analysis_only_limit(self):
        raw=np.array([-32768,-32113,-32112,0,32112,32113,32767],dtype='<i2'); w=np.full(7,.5)
        x,weight,count=analysis_input(raw,w)
        np.testing.assert_array_equal(x,np.array([-32112,-32112,-32112,0,32112,32112,32112])/32768.)
        np.testing.assert_array_equal(weight,[0,0,.5,.5,.5,0,0]); self.assertEqual(count,4)
        np.testing.assert_array_equal(w,np.full(7,.5)); self.assertEqual(raw[0],-32768)

    def test_long_bound_and_terminal(self):
        raw=fixture(96017); s=CascadeStream(ORIGIN); out=[]
        with self.assertRaises(ValueError): s.push(np.zeros(512))
        for i in range(0,len(raw),512):
            end=min(i+512,len(raw)); s.advance(end+PRE,[]); out.extend(s.push(raw[i:end]))
        out.extend(s.finish()); np.testing.assert_array_equal(np.concatenate([x for _,x in out]),raw)
        self.assertLessEqual(s.high_water,RESIDUAL_CAP); self.assertLessEqual(s.base.weight_high,TAP_CAP)
        self.assertLessEqual(s.base.pitch_high,64)
        with self.assertRaises(RuntimeError): s.finish()
        with self.assertRaises(RuntimeError): s.push(raw[:1])
        with self.assertRaises(RuntimeError): s.advance(len(raw)+PRE+1,[])

if __name__=='__main__': unittest.main()
