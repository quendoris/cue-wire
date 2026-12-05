import sys
from pathlib import Path
import unittest
from fractions import Fraction
import random
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m89_clock import ClockMap, Interval

T=10**18


class ClockTests(unittest.TestCase):
    def test_exact_nominal_and_ties(self):
        m=ClockMap(drift_ppm=0);m.observe(4800,T,T)
        self.assertEqual(m.project(T+31250),Interval(4802,4802))
        self.assertEqual(m.project(T-31250),Interval(4798,4798))
        self.assertEqual(m.unique_anchor(T+10000000),5280)
        m.observe(5280,T+10000000,T+10000000)
        self.assertEqual(m.unique_anchor(T),4800)

    def test_uncertainty_and_horizon(self):
        m=ClockMap();m.observe(4800,T-50000,T+50000)
        self.assertEqual(m.project(T),Interval(4798,4802))
        with self.assertRaises(ValueError):m.unique_anchor(T)
        with self.assertRaises(ValueError):m.project(T+100000000)
        self.assertIsNone(m.fault)
        self.assertEqual(m.project(T),Interval(4798,4802))

    def test_seeded_affine_containment(self):
        rng=random.Random(20261205)
        for _ in range(10000):
            rate=Fraction(48000*(1000000+rng.randint(-200,200)),10**15)
            t=T+rng.randint(-1000000,1000000)
            a=rng.randint(0,100000)
            m=ClockMap();m.observe(a,t-rng.randint(0,50000),t+rng.randint(0,50000))
            e=t+rng.randint(-90000000,90000000)
            actual=round(a+(e-t)*rate)
            bound=m.project(e-rng.randint(0,50000),e+rng.randint(0,50000))
            self.assertLessEqual(bound.first,actual)
            self.assertLessEqual(actual,bound.last)

    def test_observation_fault_latched(self):
        for sample,lo,hi in ((4800,T+1,T+1),(5280,T-1,T+1),
                             (5400,T+10000000,T+10000000),
                             (9600,T+100000001,T+100000001)):
            m=ClockMap();m.observe(4800,T,T)
            with self.assertRaises(RuntimeError):m.observe(sample,lo,hi)
            self.assertIsNotNone(m.fault)
            with self.assertRaises(RuntimeError):m.project(T)
            with self.assertRaises(RuntimeError):m.observe(5280,T+10000000,T+10000000)

    def test_watermark_and_preorigin(self):
        m=ClockMap(drift_ppm=0);m.observe(480,T,T)
        self.assertEqual(m.watermark_bound(T+20000000,5000000),1200)
        self.assertEqual(m.watermark_bound(T,20000000),0)
        with self.assertRaises(ValueError):m.unique_anchor(T-20000000)
        with self.assertRaises(ValueError):m.watermark_bound(T,-1)

    def test_repeated_bracket_and_drift(self):
        m=ClockMap();m.observe(0,T-1000,T+1000)
        for i in range(1,1001):
            t=T+i*10000000
            m.observe(i*480,t-1000,t+1000)
            r=m.project(t+5000000)
            self.assertLessEqual(r.first,i*480+240)
            self.assertGreaterEqual(r.last,i*480+240)
        self.assertEqual(m.anchor.sample,480000)

if __name__=='__main__':unittest.main()
