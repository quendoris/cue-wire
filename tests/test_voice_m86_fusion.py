import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from collections import namedtuple
from voice_m86_fusion import Fusion, sample_anchor, PRE, POST, FRAME, HORIZON, MAX_EVENTS

Row = namedtuple('Row','end_sample held')
ORIGIN = 10**18


def event(n, kind='keyboard_press'):
    return {'kind':kind,'t_monotonic_ns':ORIGIN+(n*10**9+24000)//48000}


class FusionTests(unittest.TestCase):
    def test_integer_clock(self):
        for n in (-48001,-1,0,1,240,48001,10**9):
            self.assertEqual(sample_anchor(event(n)['t_monotonic_ns'],ORIGIN),n)
        self.assertEqual(sample_anchor(31250,0),2)
        self.assertEqual(sample_anchor(93750,0),4)
        self.assertEqual(sample_anchor(-31250,0),-2)

    def test_exclusive_boundary_and_complete_empty(self):
        s=Fusion(ORIGIN)
        s.advance(FRAME+PRE-1,[])
        self.assertEqual(s.resolve().event_status,'unknown')
        s.advance(2*FRAME+PRE,[event(2*FRAME+PRE-1)])
        self.assertEqual(s.resolve().event_status,'keyboard')
        s=Fusion(ORIGIN)
        s.advance(FRAME+PRE,[])
        self.assertEqual(s.resolve().event_status,'none')
        s.advance(2*FRAME+PRE,[event(FRAME+PRE)])
        self.assertEqual(s.resolve().event_status,'keyboard')

    def test_late_missing_and_immutable_prefix(self):
        s=Fusion(ORIGIN)
        first=s.resolve(Row(240,True))
        self.assertEqual((first.event_status,first.protection),('unknown','protect'))
        s.advance(2000,[event(100)])
        self.assertEqual(s.resolve(Row(480,False),Row(480,False)).event_status,'keyboard')
        with self.assertRaises(ValueError): s.advance(3000,[event(1999)])
        self.assertEqual(s.watermark,2000)
        self.assertEqual(first.event_status,'unknown')
        self.assertEqual(s.resolve().protection,'unknown')

    def test_overlap_expiry_and_fusion(self):
        s=Fusion(ORIGIN)
        s.advance(10000,[event(0),event(240,'mouse_release')])
        self.assertEqual(s.resolve(Row(240,False),Row(240,True)).event_status,'mixed')
        while s.cursor<POST:
            self.assertEqual(s.resolve().event_status,'mixed')
        self.assertEqual(s.resolve().event_status,'mouse')
        self.assertEqual(s.resolve().event_status,'none')
        self.assertEqual(s._events,[])

    def test_invalid_capacity_and_close(self):
        s=Fusion(ORIGIN)
        for watermark,events in ((HORIZON+1,[]),(100,[dict(event(0),key=3)]),(100,[event(100)]),(100,[event(0)]*(MAX_EVENTS+1))):
            with self.assertRaises(ValueError): s.advance(watermark,events)
            self.assertEqual((s.watermark,s.cursor,s._events),(0,0,[]))
        with self.assertRaises(ValueError): s.resolve(Row(480,True))
        self.assertEqual(s.cursor,0)
        s.advance(100,[event(0)]*MAX_EVENTS)
        with self.assertRaises(ValueError): s.advance(101,[event(100)])
        self.assertEqual(s.watermark,100)
        s.finish()
        self.assertEqual(s._events,[])
        with self.assertRaises(RuntimeError): s.resolve()
        with self.assertRaises(RuntimeError): s.advance(101,[])
        with self.assertRaises(RuntimeError): s.finish()

    def test_real_evidence_types(self):
        import numpy as np
        from voice_m86_periodicity import PeriodicityStream
        from voice_m86_broadband import BroadbandStream
        p, b, s = PeriodicityStream(), BroadbandStream(), Fusion(ORIGIN)
        x = .1*np.sin(2*np.pi*173*np.arange(4800)/48000)
        periodic, broadband = {}, {}
        for i in range(0,len(x),137):
            periodic.update((r.end_sample,r) for r in p.push(x[i:i+137]))
            broadband.update((r.end_sample,r) for r in b.push(x[i:i+137]))
        s.advance(len(x)+PRE,[])
        for end in range(FRAME,len(x)+1,FRAME):
            d=s.resolve(periodic.get(end),broadband[end])
            self.assertEqual(d.event_status,'none')
            self.assertEqual(d.periodic_hold,periodic[end].held if end in periodic else None)
            self.assertEqual(d.broadband_hold,broadband[end].held)
        self.assertEqual(s.cursor,len(x))

if __name__=='__main__': unittest.main()
