import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m89_shared import SharedAnalysis,SharedHPSS,SharedTail,SharedCompactStream,SHARED_CAP
from voice_m88_compact import CompactKernel,CompactStream
from voice_m89_paced import paced
from test_voice_m89_paced import Clock
from test_voice_m88_ready import replay
from test_voice_m87_cascade import fixture,event,ORIGIN


def kernels(x,chunk,shared):
    bus=SharedAnalysis()
    h,t=(SharedHPSS(bus),SharedTail(bus)) if shared else (CompactKernel('hpss'),CompactKernel('tail'))
    g=np.tile([173.,1.,1.],((len(x)+127)//128+1,1))
    g[::3]=[0.,0.,1.]
    a=[];b=[]
    for i in range(0,len(x),chunk):
        j=min(i+chunk,len(x))
        a.extend(h.push(x[i:j]))
        b.extend(t.push(x[i:j],g[(i+127)//128:(j+127)//128]))
        bus.check()
    a.extend(h.finish());b.extend(t.finish(g[-1:]))
    bus.check()
    for q in (a,b):
        cursor=0
        for start,v in q:
            assert start==cursor
            cursor+=len(v)
        assert cursor==len(x)
    return tuple(np.concatenate([y for _,y in q]) for q in (a,b)),bus


class SharedTests(unittest.TestCase):
    def test_exact_independent_references(self):
        rng=np.random.default_rng(20261205)
        for n in (1024,1025,2049,12017):
            x=rng.normal(0,.04,n)
            expected,_=kernels(x,240,False)
            for chunk in (137,240,512):
                actual,bus=kernels(x,chunk,True)
                for a,b in zip(expected,actual):
                    np.testing.assert_array_equal(a,b)
                self.assertEqual(bus.produced,(n+127)//128+1)
                self.assertEqual(bus.produced,bus.consumed)
                self.assertLessEqual(bus.high_water,SHARED_CAP)

    def test_bus_contract(self):
        bus=SharedAnalysis()
        frame=tuple(np.zeros(3) for _ in range(3))
        with self.assertRaises(RuntimeError):bus.put(1,frame)
        bus.put(0,frame)
        self.assertTrue(all(not x.flags.writeable for x in frame))
        with self.assertRaises(RuntimeError):bus.check()
        with self.assertRaises(RuntimeError):bus.take(1)
        self.assertIs(bus.take(0),frame)
        bus.check()
        with self.assertRaises(RuntimeError):bus.take(0)

    def test_exact_cascade_and_fragmentation(self):
        raw=fixture();events=[event(9600),event(15000)]
        for profile in ('standard','strong'):
            expected,old,first=replay(CompactStream,raw,events,512,profile)
            self.assertTrue(np.any(expected!=raw))
            for chunk in (137,512):
                actual,new,other=replay(SharedCompactStream,raw,events,chunk,profile)
                np.testing.assert_array_equal(actual,expected)
                self.assertEqual(new.nonzero_weights,old.nonzero_weights)
                self.assertEqual(new.residual_changed,old.residual_changed)
                self.assertEqual(new.overflow_bypassed,old.overflow_bypassed)
                self.assertEqual(new.shared.produced,(len(raw)+127)//128+1)
                self.assertFalse(new.shared.pending)
                if chunk==512:self.assertEqual(first,other)

    def test_short_and_terminal(self):
        for n in (0,1,239,512,1023,1024,1025,1919,1920,1921):
            raw=fixture(n)
            actual,s,_=replay(SharedCompactStream,raw,[],137)
            np.testing.assert_array_equal(actual,raw)
            self.assertEqual(s.emitted,n)
            s.shared.check()

    def test_paced_no_future_seal(self):
        raw=fixture();events=[(9600,event(9600)),(15000,event(15000))]
        a=Clock();b=Clock()
        old,ro=paced(raw,CompactStream(ORIGIN),events,clock=a.read,sleep=a.sleep)
        new,rn=paced(raw,SharedCompactStream(ORIGIN),events,clock=b.read,sleep=b.sleep)
        np.testing.assert_array_equal(new,old)
        self.assertEqual(ro,rn)
        self.assertTrue(np.any(new!=raw))

if __name__=='__main__':unittest.main()
