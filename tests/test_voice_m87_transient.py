import sys
from pathlib import Path
import unittest
import numpy as np
from scipy import signal
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m87_transient import TransientStream, FRAME, HISTORY, MIN_RMS


def replay(x, sizes):
    s = TransientStream()
    rows = []
    i = j = 0
    while i < len(x):
        end = min(len(x), i+sizes[j%len(sizes)])
        rows.extend(s.push(x[i:end]))
        i, j = end, j+1
    rows.extend(s.finish())
    return rows,s


class TransientTests(unittest.TestCase):
    def test_exact_fragmentation_and_bounds(self):
        x = np.random.default_rng(20261205).normal(0,.02,12017)
        expected,_ = replay(x,(512,))
        for sizes in ((1,), (137,), (1,47,511,33)):
            rows,s = replay(x,sizes)
            self.assertEqual(rows,expected)
            self.assertEqual([r.end_sample for r in rows],list(range(FRAME,len(x)+1,FRAME)))
            self.assertLessEqual(s.high_water,FRAME-1+512)
            self.assertEqual(len(s._history)+len(s._pending),0)

    def test_causal_filter_and_background_reference(self):
        x = np.random.default_rng(7).normal(0,.03,12017)
        rows,_ = replay(x,(137,))
        sos = signal.butter(4,(1300,9000),btype='bandpass',fs=48000,output='sos')
        y = signal.sosfilt(sos,x)
        rms = np.sqrt(np.mean(y[:len(rows)*FRAME].reshape(-1,FRAME)**2,axis=1))
        np.testing.assert_array_equal([r.rms for r in rows],rms)
        for i,r in enumerate(rows):
            if i<HISTORY:
                self.assertIsNone(r.transient)
            else:
                bg=float(np.median(rms[i-93:i-31]))
                self.assertEqual(r.background,bg)
                self.assertEqual(r.threshold,max(MIN_RMS,4*max(bg,1e-9)))
                self.assertEqual(r.transient,r.rms>=r.threshold)

    def test_prefix_and_partial_eof(self):
        x = np.random.default_rng(5).normal(0,.02,10001)
        n=4801
        rows,_=replay(x[:n],(137,))
        x[n:]*=-3
        self.assertEqual(rows,replay(x,(512,))[0][:len(rows)])
        self.assertEqual(rows[-1].end_sample,4800)

    def test_impulse_and_silence(self):
        x=np.zeros(24000)
        rows,_=replay(x,(512,))
        self.assertTrue(all(r.transient is False for r in rows[HISTORY:]))
        x[9600]=.5
        rows,_=replay(x,(137,))
        self.assertTrue(any(r.transient for r in rows if 9600<r.end_sample<=9840))
        self.assertTrue(all(not r.transient for r in rows if r.end_sample>11000))

    def test_speech_like_counterexample(self):
        x=np.zeros(24000)
        x[9600:14400]=np.random.default_rng(12).normal(0,.04,4800)
        rows,_=replay(x,(512,))
        # A fricative-like onset also triggers: this is not click identity.
        self.assertTrue(any(r.transient for r in rows if 9600<r.end_sample<=9840))

    def test_invalid_state_and_finish(self):
        s=TransientStream(); s.push(np.zeros(113))
        before=(s.received,s.frames,s.high_water,tuple(s._history))
        pending,state=s._pending.copy(),s._state.copy()
        for x in (np.array([np.nan]),np.array([1.1]),np.zeros(513),np.array([1j]),np.zeros((1,1))):
            with self.assertRaises(ValueError): s.push(x)
            self.assertEqual((s.received,s.frames,s.high_water,tuple(s._history)),before)
            np.testing.assert_array_equal(s._pending,pending)
            np.testing.assert_array_equal(s._state,state)
        self.assertEqual(s.finish(),[])
        with self.assertRaises(RuntimeError): s.push(np.zeros(1))
        with self.assertRaises(RuntimeError): s.finish()

if __name__=='__main__': unittest.main()
