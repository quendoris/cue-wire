import unittest
from unittest.mock import patch
import numpy as np
from test_voice_m87_cascade import reference, fixture, event, ORIGIN
import test_voice_m87_cascade as oracle
from voice_m87_cascade import CascadeStream, STRONG_ATTACK_GAIN, STRONG_TAIL_GAIN
from voice_m86_fusion import PRE


def replay(raw, events, chunk, profile):
    s=CascadeStream(ORIGIN, profile=profile)
    s.advance(len(raw)+PRE,events)
    parts=[]
    for i in range(0,len(raw),chunk):
        parts.extend(s.push(raw[i:i+chunk]))
    parts.extend(s.finish())
    pos=0
    for a,x in parts:
        if a!=pos: raise AssertionError('gap')
        pos+=len(x)
    if pos!=len(raw): raise AssertionError('length')
    return np.concatenate([x for _,x in parts]),s


class StrongTests(unittest.TestCase):
    def test_strong_exact_reference_and_support(self):
        raw=fixture(); events=[event(9600),event(15000)]
        standard,base,w=reference(raw,events)
        with patch.object(oracle,'ATTACK_GAIN',STRONG_ATTACK_GAIN), patch.object(oracle,'TAIL_GAIN',STRONG_TAIL_GAIN):
            expected,base2,w2=reference(raw,events)
        np.testing.assert_array_equal(base,base2)
        np.testing.assert_array_equal(w,w2)
        self.assertTrue(np.any(standard!=expected))
        for chunk in (137,512):
            y,s=replay(raw,events,chunk,'strong')
            np.testing.assert_array_equal(y,expected)
            np.testing.assert_array_equal(y[w==0],raw[w==0])
            self.assertEqual(s.base.nonzero_weights,np.count_nonzero(w))
            self.assertEqual(s.overflow_bypassed,0)
        y,_=replay(raw,events,512,'standard')
        np.testing.assert_array_equal(y,standard)

    def test_dry_and_mouse(self):
        raw=fixture()
        for events in ([],[event(9600,'mouse_press')]):
            y,s=replay(raw,events,512,'strong')
            np.testing.assert_array_equal(y,raw)
            self.assertEqual(s.residual_changed,0)

    def test_profile_validation_and_instance_isolation(self):
        with self.assertRaises(ValueError): CascadeStream(ORIGIN,profile='unknown')
        a=CascadeStream(ORIGIN); b=CascadeStream(ORIGIN,profile='strong')
        self.assertEqual((a._attack_gain,a._tail_gain),(.75,.50))
        self.assertEqual((b._attack_gain,b._tail_gain),(1.125,.75))
        self.assertEqual((a._attack_gain,a._tail_gain),(.75,.50))

if __name__=='__main__': unittest.main()
