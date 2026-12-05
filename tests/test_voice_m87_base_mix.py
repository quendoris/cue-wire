import sys
from pathlib import Path
import unittest
from collections import namedtuple
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m87_base_mix import AlignedBaseMixer, frame_policy, frame_weight, CAPACITY, MAX_GAIN, VOICED_GAIN

P=namedtuple('P','end_sample periodic held')
B=namedtuple('B','end_sample distributed sustained held')


class BaseMixTests(unittest.TestCase):
    def test_policy_precedence(self):
        e=240; p=P(e,False,False); b=B(e,False,False,False)
        self.assertEqual(frame_policy(e,p,b).gain,MAX_GAIN)
        for pr in (P(e,True,True),P(e,False,True)):
            self.assertEqual(frame_policy(e,pr,b).gain,VOICED_GAIN)
            for br in (B(e,True,False,False),B(e,False,False,True)):
                self.assertEqual(frame_policy(e,pr,br).gain,0.)
        self.assertEqual(frame_policy(e,None,b).gain,0.)
        self.assertEqual(frame_policy(e,p,None).gain,0.)
        with self.assertRaises(ValueError): frame_policy(e,P(480,True,True),b)

    def test_weight_support_and_eof(self):
        m=np.linspace(0,1,240); m[:50]=0
        w,p=frame_weight(0,m,P(240,True,True),B(240,False,False,False))
        np.testing.assert_array_equal(w,m*VOICED_GAIN)
        self.assertEqual(p.reason,'periodic_protection')
        self.assertFalse(frame_weight(0,m,None,None)[0].any())
        self.assertFalse(frame_weight(240,m[:13],None,None)[0].any())
        with self.assertRaises(ValueError): frame_weight(1,m,None,None)
        with self.assertRaises(ValueError): frame_weight(0,np.full(240,1.01),None,None)

    def test_exact_pcm_and_overflow_bypass(self):
        s=AlignedBaseMixer()
        raw=np.array([-32768,32767,1,-1,4000,-4000],dtype='<i2')
        w=np.array([0,.5,.5,.5,.25,.25])
        r=np.array([1.,-1.,1/32768.,-1/32768.,.1,-.1])
        s.push_input(0,raw,w)
        start,out=s.consume(0,r)
        self.assertEqual(start,0)
        np.testing.assert_array_equal(out,[-32768,32767,0,0,3181,-3181])
        self.assertEqual(s.overflow_bypassed,1)
        s.finish()

    def test_fragmentation_and_bounds(self):
        rng=np.random.default_rng(20261205)
        raw=rng.integers(-10000,10000,96017,dtype=np.int16)
        weight=rng.choice([0.,.25,.5],len(raw)); ref=rng.normal(0,.03,len(raw))
        expected=np.rint(raw.astype(float)-32768*(weight*ref)).astype('<i2')
        for chunk in (137,512):
            s=AlignedBaseMixer(); out=[]; i=j=0
            while i<len(raw):
                end=min(i+chunk,len(raw)); s.push_input(i,raw[i:end],weight[i:end]); i=end
                while i-j>=4864:
                    start,pcm=s.consume(j,ref[j:j+512]); self.assertEqual(start,j)
                    out.append(pcm); j+=len(pcm)
            while j<i:
                _,pcm=s.consume(j,ref[j:min(j+512,i)]); out.append(pcm); j+=len(pcm)
            s.finish()
            np.testing.assert_array_equal(np.concatenate(out),expected)
            self.assertLessEqual(s.high_water,CAPACITY)
            self.assertEqual(s.overflow_bypassed,0)

    def test_invalid_and_finish(self):
        s=AlignedBaseMixer(); raw=np.zeros(512,dtype='<i2'); w=np.zeros(512)
        s.push_input(0,raw,w)
        for _ in range(CAPACITY//512-1): s.push_input(s.received,raw,w)
        s.push_input(s.received,raw[:CAPACITY%512],w[:CAPACITY%512])
        before=(s.received,s.emitted,s.high_water,s.overflow_bypassed)
        with self.assertRaises(ValueError): s.push_input(s.received,raw,w)
        with self.assertRaises(ValueError): s.push_input(0,raw,w)
        with self.assertRaises(ValueError): s.consume(1,w)
        with self.assertRaises(ValueError): s.consume(0,np.full(512,np.nan))
        with self.assertRaises(ValueError): s.finish()
        self.assertEqual((s.received,s.emitted,s.high_water,s.overflow_bypassed),before)
        while s.emitted<s.received: s.consume(s.emitted,w[:min(512,s.received-s.emitted)])
        s.finish()
        with self.assertRaises(RuntimeError): s.consume(s.emitted,w)
        with self.assertRaises(RuntimeError): s.push_input(s.received,raw,w)

    def test_real_hpss_join(self):
        from voice_m85_incremental_stream import IncrementalStream
        from voice_m6_percussive_hpss import harmonic_percussive_reference
        n=48017; t=np.arange(n)/48000
        raw=np.rint((.1*np.sin(2*np.pi*173*t)+.02*np.random.default_rng(7).normal(size=n))*32768).astype('<i2')
        x=raw.astype(float)/32768.; w=np.where((np.arange(n)//240)%3==0,0.,.25)
        expected_ref,_=harmonic_percussive_reference(x)
        expected=np.rint(raw.astype(float)-32768*(w*expected_ref)).astype('<i2')
        for chunk in (137,512):
            s=AlignedBaseMixer(); h=IncrementalStream('hpss'); out=[]
            for i in range(0,n,chunk):
                j=min(i+chunk,n); s.push_input(i,raw[i:j],w[i:j])
                out.extend(s.consume(a,r)[1] for a,r in h.push(x[i:j]))
            out.extend(s.consume(a,r)[1] for a,r in h.finish()); s.finish()
            np.testing.assert_array_equal(np.concatenate(out),expected)
            self.assertLessEqual(s.high_water,CAPACITY)

if __name__=='__main__': unittest.main()
