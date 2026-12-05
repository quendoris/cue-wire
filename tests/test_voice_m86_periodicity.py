import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from voice_m86_periodicity import PeriodicityStream, HOLD


def replay(x, sizes):
    s = PeriodicityStream()
    i = j = 0
    rows = []
    while i < len(x):
        end = min(len(x), i+sizes[j%len(sizes)])
        rows.extend(s.push(x[i:end]))
        i, j = end, j+1
    rows.extend(s.finish())
    return rows, s


class PeriodicityTests(unittest.TestCase):
    def test_fragmentation_and_clock(self):
        rng = np.random.default_rng(20261205)
        t = np.arange(48137)/48000
        x = .1*np.sin(2*np.pi*173*t)+.03*rng.standard_normal(len(t))
        expected, _ = replay(x,(512,))
        for sizes in ((1,), (137,), (1,127,511,33)):
            actual, s = replay(x,sizes)
            self.assertEqual(actual,expected)
            self.assertEqual([r.end_sample for r in actual], list(range(2400,len(x)+1,240)))
            self.assertEqual(s.decimated,len(x)//24)
            self.assertEqual(len(s._history),0)

    def test_prefix_and_startup(self):
        x = .1*np.sin(2*np.pi*173*np.arange(48000)/48000)
        s = PeriodicityStream()
        for i in range(0,2399,137):
            self.assertEqual(s.push(x[i:min(i+137,2399)]),[])
        row = s.push(x[2399:2400])
        self.assertEqual(len(row),1)
        self.assertEqual(row[0].end_sample,2400)
        changed=x.copy(); changed[2400:]*=-1
        self.assertEqual(row,replay(x,(512,))[0][:1])
        self.assertEqual(row,replay(changed,(137,))[0][:1])

    def test_tones_and_silence(self):
        for hz in (110, 173, 240):
            rows,_=replay(.1*np.sin(2*np.pi*hz*np.arange(48000)/48000),(512,))
            stable=[r for r in rows if r.end_sample>=12000]
            self.assertTrue(all(r.periodic and r.held for r in stable))
            self.assertTrue(all(abs(r.pitch_hz-hz)/hz<.10 for r in stable))
        rows,_=replay(np.zeros(48000),(512,))
        self.assertTrue(all(not r.periodic and not r.held and r.pitch_hz==0 for r in rows))

    def test_hold_and_expiry(self):
        x=np.zeros(48000); x[:24000]=.1*np.sin(2*np.pi*173*np.arange(24000)/48000)
        rows,_=replay(x,(137,))
        last=max(r.end_sample for r in rows if r.periodic)
        self.assertTrue(any(not r.periodic and r.held for r in rows))
        for r in rows:
            if r.end_sample>last:
                self.assertEqual(r.held,r.end_sample<last+HOLD)
        self.assertFalse(rows[-1].held)

    def test_invalid_and_finish(self):
        s=PeriodicityStream(); s.push(np.zeros(13))
        before=(s.received,s.decimated,s.frames,tuple(s._history),s._state.copy())
        for bad in (np.array([np.nan]),np.array([1.1]),np.zeros(513),np.array([1j]),np.zeros((1,1))):
            with self.assertRaises(ValueError): s.push(bad)
            self.assertEqual((s.received,s.decimated,s.frames,tuple(s._history)),before[:4])
            np.testing.assert_array_equal(s._state,before[4])
        self.assertEqual(s.finish(),[])
        with self.assertRaises(RuntimeError): s.push(np.zeros(1))
        with self.assertRaises(RuntimeError): s.finish()

if __name__=='__main__': unittest.main()
