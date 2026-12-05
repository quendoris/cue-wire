import unittest
import numpy as np
from test_voice_m87_cascade import fixture, event, ORIGIN
from voice_m87_cascade import CascadeStream
from voice_m88_early_hpss import EarlyCascadeStream
from voice_m86_fusion import PRE
from voice_m87_base_mix import CAPACITY
from voice_m87_scheduler import FRONT_CAP


def replay(cls, raw, sizes, events, profile, *, rolling=False, seal=True):
    s=cls(ORIGIN,profile=profile)
    i=j=idx=0; out=[]; first=None
    if seal and not rolling: s.advance(len(raw)+PRE,events)
    from voice_m86_fusion import sample_anchor
    anchors=[sample_anchor(e['t_monotonic_ns'],ORIGIN) for e in events]
    while i<len(raw):
        end=min(i+sizes[j%len(sizes)],len(raw))
        if rolling:
            begin=idx
            while idx<len(events) and anchors[idx]<end+PRE: idx+=1
            s.advance(end+PRE,events[begin:idx])
        pairs=s.push(raw[i:end])
        if pairs and first is None: first=end
        out.extend(pairs); i,j=end,j+1
    s.regular_mixer_peak=s.base._mix.high_water
    out.extend(s.finish())
    pos=0
    for a,x in out:
        assert a==pos and x.dtype==np.dtype('<i2') and len(x)==min(512,len(raw)-pos)
        pos+=len(x)
    assert pos==len(raw)
    return np.concatenate([x for _,x in out]) if out else raw.copy(),s,first


class EarlyTests(unittest.TestCase):
    def test_exact_profiles_and_fragmentation(self):
        raw=fixture(); events=[event(9600),event(15000)]
        for profile in ('standard','strong'):
            expected,old,_=replay(CascadeStream,raw,(512,),events,profile)
            self.assertTrue(np.any(expected!=raw))
            for sizes in ((512,),(137,),(1,127,511,33)):
                got,new,_=replay(EarlyCascadeStream,raw,sizes,events,profile)
                np.testing.assert_array_equal(got,expected)
                self.assertEqual(new.residual_changed,old.residual_changed)
                self.assertEqual(new.base.nonzero_weights,old.base.nonzero_weights)
                self.assertEqual(new.overflow_bypassed,old.overflow_bypassed)
                self.assertEqual(new.unsafe_analysis,old.unsafe_analysis)
                self.assertEqual(new.base._mix.overflow_bypassed,old.base._mix.overflow_bypassed)

    def test_first_output_and_queue_reduction(self):
        raw=fixture(); events=[event(9600),event(15000)]
        old,s,t=replay(CascadeStream,raw,(1,),events,'strong')
        new,q,u=replay(EarlyCascadeStream,raw,(1,),events,'strong')
        np.testing.assert_array_equal(old,new)
        self.assertEqual((t,u),(12000,10560))
        self.assertLess(q.base._mix.high_water,s.base._mix.high_water)
        self.assertEqual((s.regular_mixer_peak,q.regular_mixer_peak),(5088,3648))
        self.assertLessEqual(q.base._mix.high_water,CAPACITY)

    def test_short_partial_eof(self):
        for n in (0,1,239,240,2047,2048,2049,4863,4864,5039,5040,10559,10560,10561,12001):
            raw=fixture(n)
            got,s,_=replay(EarlyCascadeStream,raw,(137,),[],'strong')
            np.testing.assert_array_equal(got,raw)
            self.assertEqual(s.emitted,n)
            self.assertFalse(s._queue or s._attacks or len(s.base.weights) or s.base.pitch)

    def test_rolling_watermarks_and_long_bounds(self):
        raw=fixture(96017); events=[event(9600),event(15000),event(78000)]
        old,p,_=replay(CascadeStream,raw,(137,),events,'strong',rolling=True)
        new,s,_=replay(EarlyCascadeStream,raw,(137,),events,'strong',rolling=True)
        np.testing.assert_array_equal(new,old)
        self.assertLessEqual(s.base.high_water_front,FRONT_CAP)
        self.assertLessEqual(s.base._mix.high_water,CAPACITY)
        self.assertLessEqual(s.high_water,6400)
        self.assertLessEqual(s.base.weight_high,8192)
        self.assertLessEqual(s.base.pitch_high,64)
        self.assertLess(s.base._mix.high_water,p.base._mix.high_water)

    def test_unknown_and_mouse_dry(self):
        raw=fixture()
        for events,seal in (([],False),([event(9600,'mouse_press')],True)):
            got,s,_=replay(EarlyCascadeStream,raw,(512,),events,'strong',seal=seal)
            np.testing.assert_array_equal(got,raw)
            self.assertEqual(s.residual_changed,0)
            self.assertEqual(s.base.nonzero_weights,0)

if __name__=='__main__': unittest.main()
