"""Synthetic integration tests; no private recording required."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m87_hybrid_ab import process,protection,spectral
from voice_m86_fusion import KINDS
from voice_m6_percussive_hpss import harmonic_percussive_reference,add_event_limited_reference

ORIGIN=10**18
OFFSETS={k:0 for k in KINDS}


def event(n,kind='keyboard_press'):
    return {'kind':kind,'t_monotonic_ns':ORIGIN+(n*10**9+24000)//48000}


def fixture(n=16001):
    x=.06*np.sin(2*np.pi*173*np.arange(n)/48000)
    x[8000:8002]+=.3
    raw=np.rint(x*32768).astype('<i2')
    mic=raw.astype(np.float64)/32768.
    mask=np.zeros(n,np.float32)
    mask[7424:min(n,14000)]=.8
    guard=np.ones(n,np.float32)
    return mic,raw,raw.copy(),mask,guard


class HybridTests(unittest.TestCase):
    def test_fragmentation_and_exact_off_gate(self):
        args=fixture()
        a,c,g,report=process(*args,[event(8000)],OFFSETS,ORIGIN,chunk=512)
        b,d,h,other=process(*args,[event(8000)],OFFSETS,ORIGIN,chunk=137)
        np.testing.assert_array_equal(a,b)
        np.testing.assert_array_equal(c,d)
        np.testing.assert_array_equal(g,h)
        self.assertEqual(report,other)
        self.assertGreater(report['residual_allowed_samples'],0)
        self.assertGreater(report['total_changed_samples'],0)
        np.testing.assert_array_equal(a[args[3]==0],args[1][args[3]==0])
        np.testing.assert_array_equal(a[g==0],c[g==0])

    def test_no_event_dry_identity(self):
        mic,raw,base,mask,guard=fixture()
        mask[:]=0
        out,c,g,report=process(mic,raw,base,mask,guard,[],OFFSETS,ORIGIN)
        np.testing.assert_array_equal(out,raw)
        np.testing.assert_array_equal(c,raw)
        self.assertFalse(np.any(g))
        self.assertEqual(report['total_changed_samples'],0)

    def test_mouse_only_and_unknown_pitch_bypass_residual(self):
        args=fixture()
        a,c,g,_=process(*args,[event(8000,'mouse_press')],OFFSETS,ORIGIN)
        self.assertFalse(np.any(g))
        np.testing.assert_array_equal(a,c)
        mic=np.zeros(16001)
        allowed,guards,_=protection(mic,[event(8000)],OFFSETS,ORIGIN,512)
        self.assertFalse(np.any(allowed))
        self.assertTrue(np.all(guards[:,1]==0))
        self.assertTrue(np.all(guards[:,2]==1))

    def test_broadband_veto_and_partial_eof(self):
        x=np.random.default_rng(20261205).normal(0,.04,16001)
        allowed,guards,counts=protection(x,[event(8000)],OFFSETS,ORIGIN,137)
        self.assertFalse(np.any(allowed[6000:14000]))
        self.assertFalse(allowed[-1])
        self.assertEqual(sum(counts.values()),len(x)//240)
        self.assertEqual(guards.shape,((len(x)+255)//256+1,3))

    def test_frozen_c006_spectral_and_pcm_equivalence(self):
        mic,raw,base,mask,guard=fixture(48001)
        ref,_=harmonic_percussive_reference(mic)
        inc=spectral('hpss',mic,137)
        np.testing.assert_array_equal(inc,ref)
        expected=add_event_limited_reference(raw,base,ref,mask,guard)['C_006_percussive_strong']
        _,c,_,_=process(mic,raw,base,mask,guard,[event(8000)],OFFSETS,ORIGIN)
        np.testing.assert_array_equal(c,expected)

    def test_invalid_metadata(self):
        x=np.zeros(4096)
        for events,offsets in (([dict(event(100),key=3)],OFFSETS),([event(-1)],OFFSETS),([],{})):
            with self.assertRaises(ValueError):
                protection(x,events,offsets,ORIGIN,512)
        with self.assertRaises(ValueError):
            process(*fixture(),[],OFFSETS,ORIGIN,chunk=0)

if __name__=='__main__': unittest.main()
