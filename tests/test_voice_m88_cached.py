import unittest
import numpy as np
from voice_m87_event_mask import EventMaskStream, FRAME
from voice_m87_transient import Evidence
from voice_m86_fusion import PRE
from voice_m88_cached import CachedMaskStream, CachedCascadeStream
from voice_m88_ready import ReadyCascadeStream
from voice_m88_profile import summarize, nearest_rank
from test_voice_m88_ready import replay
from test_voice_m87_cascade import fixture,event,ORIGIN


def masks(cls):
    s=cls(ORIGIN); out=[]
    events=[event(9600),event(9600,'keyboard_release'),event(10000),
            event(17000),event(25000),event(33000,'mouse_press')]
    s.advance(40000,events)
    for end in range(FRAME,40000+1,FRAME):
        if end==10080: row=None
        else:
            peak=(end in (9600,17040,17088))
            row=Evidence(end,.02 if peak else .0001,.0001,.0005,peak)
        out.extend(s.push(row))
    out.extend(s.finish())
    return out,s


class CachedTests(unittest.TestCase):
    def test_exact_masks_including_unknown_and_duplicate(self):
        old,_=masks(EventMaskStream)
        new,s=masks(CachedMaskStream)
        self.assertEqual(len(old),len(new))
        for a,b in zip(old,new):
            self.assertEqual((a.start,a.status),(b.start,b.status))
            np.testing.assert_array_equal(a.mask,b.mask)
        self.assertTrue(any(b.status=='unknown' for b in new))
        self.assertTrue(any(b.status=='confirmed' and b.mask.any() for b in new))
        self.assertTrue(any(b.status=='rejected' for b in new))
        self.assertGreater(s.bounds_calls,s.bounds_evaluations)
        self.assertEqual(s.bounds_evaluations,4)
        self.assertFalse(s._bounds_cache)

    def test_rolling_cascade_and_profiles(self):
        raw=fixture(96017); events=[event(9600),event(15000),event(78000)]
        for profile in ('standard','strong'):
            old,a,first=replay(ReadyCascadeStream,raw,events,137,profile)
            new,b,other=replay(CachedCascadeStream,raw,events,137,profile)
            np.testing.assert_array_equal(old,new)
            self.assertTrue(np.any(new!=raw))
            self.assertEqual(first,other)
            self.assertEqual(a.base.nonzero_weights,b.base.nonzero_weights)
            self.assertEqual(a.residual_changed,b.residual_changed)
            self.assertEqual(b.base._mask.bounds_evaluations,3)
            self.assertFalse(b.base._mask._bounds_cache)

    def test_late_event_before_expiry(self):
        a=EventMaskStream(ORIGIN); b=CachedMaskStream(ORIGIN)
        for end in range(FRAME,24000+1,FRAME):
            if end==12000:
                for s in (a,b):s.advance(13000,[event(9600)])
            row=Evidence(end,.02 if end==9648 else .0001,.0001,.0005,end==9648)
            aa=a.push(row);bb=b.push(row)
            self.assertEqual(len(aa),len(bb))
            for x,y in zip(aa,bb):
                self.assertEqual(x.status,y.status)
                np.testing.assert_array_equal(x.mask,y.mask)
        self.assertEqual(b.bounds_evaluations,1)
        a.finish();b.finish()

    def test_service_timing_exact_integer_model(self):
        # Three 1ms chunks: 2ms, 1.5ms, 0.25ms of service.
        s=summarize([48,48,48],[2000000,1500000,250000],96,123)
        self.assertEqual(s['service_over_chunk_budget_calls'],2)
        self.assertEqual(s['simulated_peak_debt_ns_ceil'],1500000)
        self.assertEqual(s['simulated_final_debt_ns_ceil'],750000)
        self.assertEqual(s['service_ns_p50'],1500000)
        self.assertEqual(s['service_ns_p99'],2000000)
        self.assertEqual(s['first_output_input_sample'],96)
        self.assertEqual(nearest_rank([5,1,3,2,4],100),5)
        with self.assertRaises(ValueError):summarize([48],[],None,0)

if __name__=='__main__':unittest.main()
