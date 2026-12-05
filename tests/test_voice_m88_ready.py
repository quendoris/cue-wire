import unittest
import numpy as np
from voice_m85_incremental_stream import IncrementalStream
from voice_m88_ready import ReadyKernel, ReadyCascadeStream
from voice_m88_early_hpss import EarlyCascadeStream
from voice_m86_fusion import PRE,sample_anchor
from test_voice_m87_cascade import fixture,event,ORIGIN


def kernel(cls,kind,x,chunk):
    s=cls(kind); parts=[]
    g=np.zeros(((len(x)+255)//256+1,3))
    g[:,0]=173.;g[:,1:]=1.
    g[::3]=[0.,0.,1.]
    for i in range(0,len(x),chunk):
        j=min(i+chunk,len(x))
        rows=g[(i+255)//256:(j+255)//256] if kind=='tail' else None
        parts.extend(s.push(x[i:j],rows))
    parts.extend(s.finish(g[-1:] if kind=='tail' else None))
    cursor=0
    for a,y in parts:
        assert a==cursor
        cursor+=len(y)
    assert cursor==len(x)
    return np.concatenate([y for _,y in parts]),s


def replay(cls,raw,events,chunk,profile='strong'):
    s=cls(ORIGIN,profile=profile);parts=[];idx=0;first=None
    anchors=[sample_anchor(e['t_monotonic_ns'],ORIGIN) for e in events]
    for i in range(0,len(raw),chunk):
        end=min(i+chunk,len(raw));begin=idx
        while idx<len(events) and anchors[idx]<end+PRE:idx+=1
        s.advance(end+PRE,events[begin:idx])
        pairs=s.push(raw[i:end])
        if pairs and first is None:first=end
        parts.extend(pairs)
    parts.extend(s.finish())
    cursor=0
    for a,y in parts:
        assert a==cursor and y.dtype==np.dtype('<i2') and 0<len(y)<=512
        cursor+=len(y)
    assert cursor==len(raw)
    return np.concatenate([y for _,y in parts]) if parts else raw.copy(),s,first


class ReadyTests(unittest.TestCase):
    def test_exact_kernel_references(self):
        x=np.random.default_rng(20261205).normal(0,.04,12017)
        for kind in ('hpss','attack','tail'):
            expected,_=kernel(IncrementalStream,kind,x,512)
            for chunk in (137,512):
                y,s=kernel(ReadyKernel,kind,x,chunk)
                np.testing.assert_array_equal(y,expected)
                self.assertEqual(s.emitted,len(x))

    def test_profiles_and_fragmentation(self):
        raw=fixture(); events=[event(9600),event(15000)]
        for profile in ('standard','strong'):
            expected,old,_=replay(EarlyCascadeStream,raw,events,512,profile)
            self.assertTrue(np.any(expected!=raw))
            for chunk in (137,512):
                got,new,_=replay(ReadyCascadeStream,raw,events,chunk,profile)
                np.testing.assert_array_equal(got,expected)
                for key in ('residual_changed','overflow_bypassed','unsafe_analysis'):
                    self.assertEqual(getattr(new,key),getattr(old,key))
                self.assertEqual(new.base.nonzero_weights,old.base.nonzero_weights)
                self.assertEqual(new.base._mix.overflow_bypassed,old.base._mix.overflow_bypassed)

    def test_first_block_and_bounds(self):
        raw=fixture(); events=[event(9600),event(15000)]
        old,p,t=replay(EarlyCascadeStream,raw,events,1)
        new,s,u=replay(ReadyCascadeStream,raw,events,1)
        np.testing.assert_array_equal(new,old)
        self.assertEqual((t,u),(10560,9600))
        self.assertLessEqual(s.high_water,6400)
        self.assertLessEqual(s.base.weight_high,8192)
        self.assertLessEqual(s.base.pitch_high,64)

    def test_short_and_terminal(self):
        for n in (0,1,239,240,2047,2048,2049,2175,2176,4351,4352,4559,4560,9599,9600,9601,12017):
            raw=fixture(n)
            y,s,_=replay(ReadyCascadeStream,raw,[],137)
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.emitted,n)
            self.assertFalse(s._queue or s._attacks or s.base.pitch or len(s.base.weights))

    def test_long_rolling_watermark(self):
        raw=fixture(96017); events=[event(9600),event(15000),event(78000)]
        old,_,_=replay(EarlyCascadeStream,raw,events,137)
        new,s,_=replay(ReadyCascadeStream,raw,events,137)
        np.testing.assert_array_equal(new,old)
        self.assertLessEqual(s.high_water,6400)
        self.assertLessEqual(s.base.weight_high,8192)
        self.assertLessEqual(s.base.pitch_high,64)
        self.assertLessEqual(s.base._mix.high_water,5376)

if __name__=='__main__': unittest.main()
