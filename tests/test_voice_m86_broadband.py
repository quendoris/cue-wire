import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from voice_m86_broadband import BroadbandStream, FRAME, RUN, HOLD


def replay(x, sizes):
    s = BroadbandStream()
    out = []
    i = j = 0
    while i < len(x):
        end = min(len(x), i+sizes[j%len(sizes)])
        out.extend(s.push(x[i:end]))
        i, j = end, j+1
    out.extend(s.finish())
    return out, s


class BroadbandTests(unittest.TestCase):
    def test_fragmentation_and_bounds(self):
        x = np.random.default_rng(20261205).normal(0,.04,48137)
        expected, _ = replay(x,(512,))
        for sizes in ((1,), (137,), (1,127,511,33)):
            rows,s = replay(x,sizes)
            self.assertEqual(rows,expected)
            self.assertEqual([r.end_sample for r in rows],list(range(FRAME,len(x)+1,FRAME)))
            self.assertLessEqual(s.high_water,FRAME-1+512)
            self.assertEqual(len(s._pending),0)

    def test_prefix_no_backdating(self):
        x = np.random.default_rng(7).normal(0,.04,4800)
        s = BroadbandStream()
        self.assertEqual(s.push(x[:239]),[])
        rows = s.push(x[239:240])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0].end_sample,240)
        x[240:] *= -2
        self.assertEqual(rows,replay(x,(137,))[0][:1])
        self.assertEqual(replay(x[:239],(137,))[0],[])

    def test_sustained_and_hold(self):
        x = np.zeros(48000)
        x[:9600] = np.random.default_rng(13).normal(0,.04,9600)
        rows,_ = replay(x,(512,))
        self.assertTrue(all(r.distributed for r in rows[:40]))
        self.assertEqual(next(r.end_sample for r in rows if r.sustained),RUN*FRAME)
        last = max(r.end_sample for r in rows if r.sustained)
        self.assertEqual(last,9600)
        for r in rows:
            if r.end_sample>last:
                self.assertEqual(r.held,r.end_sample<last+HOLD)

    def test_silence_sparse_impulses_and_ambiguity(self):
        x = np.zeros(48000)
        self.assertTrue(all(not r.held for r in replay(x,(512,))[0]))
        x[::2400] = .5
        rows,_ = replay(x,(137,))
        self.assertTrue(any(r.difference_rms>.003 for r in rows))
        self.assertTrue(all(not r.sustained for r in rows))
        # Counterexample: high-frequency periodic mechanical tone can
        # trigger this feature. Never interpret it as speech identity.
        tone = .06*np.sin(2*np.pi*3000*np.arange(4800)/48000)
        self.assertTrue(any(r.sustained for r in replay(tone,(512,))[0]))

    def test_invalid_and_finish(self):
        s = BroadbandStream(); s.push(np.zeros(13))
        before = (s.received,s.frames,s.run,s.high_water,s._previous,s._hold_until)
        pending = s._pending.copy()
        for bad in (np.array([np.nan]),np.array([1.1]),np.zeros(513),np.array([1j]),np.zeros((1,1))):
            with self.assertRaises(ValueError): s.push(bad)
            self.assertEqual((s.received,s.frames,s.run,s.high_water,s._previous,s._hold_until),before)
            np.testing.assert_array_equal(s._pending,pending)
        self.assertEqual(s.finish(),[])
        with self.assertRaises(RuntimeError): s.push(np.zeros(1))
        with self.assertRaises(RuntimeError): s.finish()

if __name__=='__main__': unittest.main()
