import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m87_event_mask import EventMaskStream, FRAME, LOOKAHEAD, PRE, POST, MAX_ROWS
from voice_m87_transient import Evidence, TransientStream

ORIGIN=10**18


def event(n,kind='keyboard_press'):
    return {'kind':kind,'t_monotonic_ns':ORIGIN+(n*10**9+24000)//48000}


def row(end,positive=False):
    return Evidence(end,.02 if positive else .0001,.0001,.0005,positive)


def replay(anchors,positive=(),missing=(),n=24000,seal=True):
    s=EventMaskStream(ORIGIN)
    if seal: s.advance(n+PRE,list(anchors))
    blocks=[]
    for end in range(FRAME,n+1,FRAME):
        blocks.extend(s.push(None if end in missing else row(end,end in positive)))
    blocks.extend(s.finish())
    assert [b.start for b in blocks]==list(range(0,n,FRAME))
    return np.concatenate([b.mask for b in blocks]),blocks,s


class EventMaskTests(unittest.TestCase):
    def test_schedule_and_eof(self):
        s=EventMaskStream(ORIGIN); s.advance(10000,[])
        for end in range(FRAME,LOOKAHEAD+1,FRAME):
            self.assertEqual(s.push(row(end)),[])
        blocks=s.push(row(LOOKAHEAD+FRAME))
        self.assertEqual(len(blocks),1)
        self.assertEqual((blocks[0].start,blocks[0].status),(0,'none'))
        tail=s.finish()
        self.assertEqual(len(tail),LOOKAHEAD//FRAME)
        self.assertTrue(all(b.status=='unknown' and not b.mask.any() for b in tail))

    def test_exact_support_and_taper(self):
        anchor=9600; end=9648
        mask,blocks,s=replay([event(anchor)],[end])
        x=np.arange(len(mask))
        lo=9600-144; hi=9600+1680
        expected=np.clip(np.minimum((x-lo)/144,(hi-1-x)/384),0.,1.)
        np.testing.assert_array_equal(mask,expected)
        self.assertEqual(mask.max(),1.)
        self.assertLessEqual(s.high_water_rows,MAX_ROWS)
        self.assertFalse(s._rows or s._events)
        self.assertFalse(blocks[0].mask.flags.writeable)

    def test_rejected_mouse_and_missing(self):
        for events,positive,missing,seal in (([event(9600)],[],[],True),
                ([event(9600,'mouse_release')],[9648],[],True),
                ([event(9600)],[9648],[9504],True),([event(9600)],[9648],[],False)):
            m,_,_=replay(events,positive,missing,seal=seal)
            self.assertFalse(m.any())
        _,b,_=replay([event(9600)],[9648],[9504])
        self.assertEqual(b[9600//FRAME].status,'unknown')

    def test_overlap_uses_max_and_unknown_veto(self):
        a,_,_=replay([event(9600)],[9648,10368])
        b,_,_=replay([event(10320)],[9648,10368])
        both,_,_=replay([event(9600),event(10320)],[9648,10368])
        np.testing.assert_array_equal(both,np.maximum(a,b))
        veto,_,_=replay([event(9600),event(10320)],[9648,10368],[10800])
        self.assertFalse(veto[10320:11000].any())

    def test_late_events_and_immutable_prefix(self):
        s=EventMaskStream(ORIGIN)
        for end in range(FRAME,LOOKAHEAD+FRAME+1,FRAME):
            out=s.push(row(end))
        first=out[0]
        self.assertEqual(first.status,'unknown')
        s.advance(2000,[event(100)])
        with self.assertRaises(ValueError): s.advance(3000,[event(1999)])
        self.assertEqual(s.watermark,2000)
        self.assertFalse(first.mask.any())
        self.assertEqual(first.status,'unknown')

    def test_real_detector_fragmentation(self):
        x=np.zeros(24017); x[9600]=.5
        results=[]
        for chunk in (137,512):
            d=TransientStream(); s=EventMaskStream(ORIGIN)
            s.advance(25000,[event(9600)])
            out=[]
            for i in range(0,len(x),chunk):
                for r in d.push(x[i:i+chunk]): out.extend(s.push(r))
            d.finish(); out.extend(s.finish())
            self.assertEqual(s.cursor,24000)
            results.append(np.concatenate([b.mask for b in out]))
        np.testing.assert_array_equal(*results)
        self.assertTrue(results[0].any())

    def test_invalid_and_bounds(self):
        s=EventMaskStream(ORIGIN)
        for w,events in ((100,[dict(event(0),key=3)]),(100,[event(100)]),(48001,[])):
            with self.assertRaises(ValueError): s.advance(w,events)
            self.assertEqual((s.watermark,s.cursor,s._events),(0,0,[]))
        for bad in (row(96),Evidence(48,float('nan'),0.,1.,False),Evidence(48,0.,0.,1.,True)):
            with self.assertRaises(ValueError): s.push(bad)
            self.assertEqual(s.received,0)
        for end in range(FRAME,96000+1,FRAME): s.push(row(end))
        self.assertLessEqual(s.high_water_rows,MAX_ROWS)
        s.finish()
        with self.assertRaises(RuntimeError): s.push(None)
        with self.assertRaises(RuntimeError): s.advance(100,[])
        with self.assertRaises(RuntimeError): s.finish()

if __name__=='__main__': unittest.main()
