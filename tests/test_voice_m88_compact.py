import unittest
import numpy as np
from scipy import signal,ndimage
from voice_m88_compact import CompactStream,SPECS,REF_CAP
from voice_m88_cached import CachedCascadeStream
from voice_m86_periodicity import PeriodicityStream
from voice_m87_cascade import SAFE_PCM
from test_voice_m88_ready import replay
from test_voice_m87_cascade import fixture,event
from test_voice_m87_scheduler import independent_reference


def oracle(raw,events):
    # Same event/protection weights; independent full-buffer spectral math.
    _,w=independent_reference(raw,events)
    x=raw.astype(float)/32768.
    p=PeriodicityStream();rows={}
    complete=len(x)//240*240
    for i in range(0,complete,137):
        rows.update((r.end_sample,r) for r in p.push(x[i:min(i+137,complete)]))
    p.finish()
    refs={}
    for kind,(N,H,r,fm) in SPECS.items():
        f,_,z=signal.stft(x.astype(np.float32),fs=48000,window='hann',
            nperseg=N,noverlap=N-H,boundary='zeros',padded=True)
        amp=np.abs(z)
        harmonic=ndimage.median_filter(amp,size=(1,2*r+1),mode='reflect')
        perc=ndimage.median_filter(amp,size=(fm,1),mode='reflect')
        if kind=='hpss':
            pe=perc*perc;he=harmonic*harmonic
            ratio=pe/(pe+he+1e-13)
            band=np.clip((f-650)/800,0,1)**2
            band*=np.clip((13500-f)/2000,0,1)
            soft=ratio*band[:,None]
        elif kind=='attack':
            ratio=perc**2/(perc**2+harmonic**2+1e-13)
            band=np.clip((f-1000)/1000,0,1)**2
            band*=np.clip((14000-f)/2000,0,1)
            soft=ratio*band[:,None]
        else:
            ratio=perc**2/(perc**2+harmonic**2+1e-13)
            band=np.clip((f-900)/950,0,1)**2
            band*=np.clip((13000-f)/2000,0,1)
            safe=[]
            for j in range(z.shape[1]):
                row=rows.get(min(j*H,complete)//240*240)
                if row is not None and row.periodic:
                    pitch=row.pitch_hz
                    safe.append(1.-np.exp(-.5*(np.abs(f-np.rint(f/pitch)*pitch)/35.)**2))
                else:safe.append(np.where(f<4200,0.,1.))
            soft=(.35+.30*ratio)*np.stack(safe,axis=1)*band[:,None]
        _,v=signal.istft(z*soft.astype(np.float32),fs=48000,window='hann',
            nperseg=N,noverlap=N-H,input_onesided=True,boundary=True)
        refs[kind]=v[:len(x)].astype(float)
    y=np.rint(raw.astype(float)-32768.*(w*refs['hpss']))
    base=raw.copy();ok=(w>0)&np.isfinite(y)&(y>=-32768)&(y<=32767)
    base[ok]=y[ok].astype('<i2')
    rw=w.copy();rw[np.abs(base.astype(np.int32))>SAFE_PCM]=0.
    y=np.rint(base.astype(float)-32768.*(rw*(1.125*refs['attack']+.75*refs['tail'])))
    out=base.copy();ok=(rw>0)&np.isfinite(y)&(y>=-32768)&(y<=32767)
    out[ok]=y[ok].astype('<i2')
    return out,w


class CompactTests(unittest.TestCase):
    def test_exact_new_oracle_and_fragments(self):
        raw=fixture();events=[event(9600),event(15000)]
        expected,w=oracle(raw,events)
        self.assertTrue(np.any(expected!=raw))
        d,_,_=replay(CachedCascadeStream,raw,events,512)
        self.assertTrue(np.any(expected!=d))
        for chunk in (1,137,512):
            got,s,_=replay(CompactStream,raw,events,chunk)
            np.testing.assert_array_equal(got,expected)
            np.testing.assert_array_equal(got[w==0],raw[w==0])
            self.assertEqual(s.nonzero_weights,np.count_nonzero(w))
            self.assertLessEqual(s.high_water,REF_CAP)
            self.assertFalse(any(s._refs.values()))

    def test_first_block_schedule(self):
        raw=fixture(12017)
        for chunk,expected in ((1,1920),(512,2048)):
            out,s,first=replay(CompactStream,raw,[],chunk)
            np.testing.assert_array_equal(out,raw)
            self.assertEqual(first,expected)

    def test_short_and_partial_eof(self):
        for n in (0,1,239,240,511,512,1023,1024,1025,1663,1919,1920,1921,12017):
            raw=fixture(n);y,s,_=replay(CompactStream,raw,[],137)
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.emitted,n)
            self.assertFalse(any(s._refs.values()) or s._frames or s._mask_parts)

    def test_rolling_long_and_mouse(self):
        raw=fixture(96017)
        y,s,_=replay(CompactStream,raw,[event(9600,'mouse_press')],137)
        np.testing.assert_array_equal(y,raw)
        self.assertLessEqual(s.high_water,REF_CAP)
        self.assertLessEqual(s._mix.high_water,5376)
        self.assertLessEqual(s.pitch_high,1)
        self.assertEqual(s.nonzero_weights,0)

    def test_missing_completeness_and_invalid_input(self):
        s=CompactStream(10**18)
        raw=fixture()
        with self.assertRaises(ValueError):s.push(np.zeros(512))
        self.assertEqual(s.received,0)
        out=[]
        for i in range(0,len(raw),512):out.extend(s.push(raw[i:i+512]))
        out.extend(s.finish())
        np.testing.assert_array_equal(np.concatenate([x for _,x in out]),raw)
        self.assertEqual(s.nonzero_weights,0)
        with self.assertRaises(RuntimeError):s.finish()

if __name__=='__main__':unittest.main()
