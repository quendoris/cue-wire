import sys
from pathlib import Path
import unittest
from collections import namedtuple
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m89_sparse import SparseSpectrum,SparseCompactStream,TILE,FUTURE,RAW_CAP,CACHE_CAP
from voice_m89_fixed import FixedCompactStream
from voice_m88_compact import CompactKernel
from voice_m89_paced import paced
from test_voice_m89_paced import Clock
from test_voice_m88_ready import replay
from test_voice_m87_cascade import fixture,event,ORIGIN

Pitch=namedtuple('Pitch','end_sample periodic pitch_hz')


def continuous(pcm,pitch):
    x=pcm.astype(float)/32768.
    n=len(x)
    def guard(j):
        p=pitch.get(min(j*128,n)//240*240)
        return [p.pitch_hz,1.,1.] if p and p.periodic else [0.,0.,1.]
    refs=[]
    for kind in ('hpss','attack','tail'):
        k=CompactKernel(kind);parts=[]
        for i in range(0,n,240):
            end=min(i+240,n)
            g=np.array([guard(j) for j in range((i+127)//128,(end+127)//128)]).reshape(-1,3)
            parts.extend(k.push(x[i:end],g if kind=='tail' else None))
        parts.extend(k.finish(np.array([guard((n+127)//128)])) if kind=='tail' else k.finish())
        refs.append(np.concatenate([v for _,v in parts]))
    return refs


class SparseTests(unittest.TestCase):
    def test_exact_tiles_with_gaps_and_eof(self):
        rng=np.random.default_rng(20261205)
        for n in (1024,1025,2049,12017,48017):
            pcm=rng.integers(-5000,5000,n,dtype=np.int16)
            pitch={i:Pitch(i,i%720!=0,173.) for i in range(240,n+1,240)}
            refs=continuous(pcm,pitch)
            for mode in ('all','sparse'):
                s=SparseSpectrum();a=0
                def drain(eof):
                    nonlocal a
                    while a<s.received and (eof or a+TILE+FUTURE<=s.received):
                        m=min(TILE,s.received-a)
                        if mode=='all' or (a//TILE)%9==0 or a+m==n:
                            for v,r in zip(s.tile(a,m,eof=eof),refs):
                                np.testing.assert_array_equal(v,r[a:a+m])
                        a+=m;s.discard(a)
                for i in range(0,n,240):
                    end=min(i+240,n)
                    s.push(i,pcm[i:end],pitch.get(end))
                    drain(False)
                drain(True)
                self.assertEqual(a,n)
                self.assertLessEqual(s.raw_peak,RAW_CAP)
                self.assertLessEqual(s.cache_peak,CACHE_CAP)
                self.assertLessEqual(s.analysis_count,2*((n+127)//128+1))

    def test_exact_profiles_and_active_support(self):
        raw=fixture();events=[event(9600),event(15000)]
        for profile in ('standard','strong'):
            a,old,first=replay(FixedCompactStream,raw,events,512,profile)
            self.assertTrue(np.any(a!=raw))
            for chunk in (1,137,512):
                b,new,other=replay(SparseCompactStream,raw,events,chunk,profile)
                np.testing.assert_array_equal(a,b)
                self.assertEqual(new.nonzero_weights,old.nonzero_weights)
                self.assertEqual(new.residual_changed,old.residual_changed)
                self.assertEqual(new.overflow_bypassed,old.overflow_bypassed)
                self.assertGreater(new.active_tiles,0)
                self.assertGreater(new.dry_tiles,new.active_tiles)
                self.assertLess(new.spectrum.analysis_count,2*old.shared.produced)
                self.assertFalse(new.spectrum.analysis or new.spectrum.synthesis or len(new.spectrum.raw))
                if chunk==512:self.assertEqual(first,other)

    def test_dry_short_and_long(self):
        for n in (0,1,239,511,1023,1024,1025,1919,1920,1921,96017):
            raw=fixture(n)
            y,s,_=replay(SparseCompactStream,raw,[],137)
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.spectrum.analysis_count,0)
            self.assertEqual(s.spectrum.synthesis_count,0)
            self.assertEqual(s.active_tiles,0)

    def test_paced_equality(self):
        raw=fixture();events=[(9600,event(9600)),(15000,event(15000))]
        a,b=Clock(),Clock()
        x,rx=paced(raw,FixedCompactStream(ORIGIN),events,clock=a.read,sleep=a.sleep)
        y,ry=paced(raw,SparseCompactStream(ORIGIN),events,clock=b.read,sleep=b.sleep)
        np.testing.assert_array_equal(x,y)
        self.assertEqual(rx,ry)

    def test_unready_tile_and_raw_gap(self):
        s=SparseSpectrum();raw=np.zeros(240,dtype='<i2')
        with self.assertRaises(RuntimeError):s.push(1,raw)
        s.push(0,raw)
        with self.assertRaises(RuntimeError):s.tile(0,240)
        with self.assertRaises(RuntimeError):s.tile(1,239,eof=True)
        self.assertEqual(s.analysis_count,0)

if __name__=='__main__':unittest.main()
