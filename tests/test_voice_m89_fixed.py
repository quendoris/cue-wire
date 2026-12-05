import sys
from pathlib import Path
import unittest
import numpy as np
from scipy import signal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m89_fixed import FixedSTFT, FixedCompactStream
from voice_m89_shared import SharedCompactStream
from voice_m89_paced import paced
from test_voice_m89_paced import Clock
from test_voice_m88_ready import replay
from test_voice_m87_cascade import fixture,event,ORIGIN


class FixedTests(unittest.TestCase):
    def test_bitwise_spectrum(self):
        rng=np.random.default_rng(20261205)
        for n in (512,1024):
            s=FixedSTFT(n)
            frames=rng.normal(0,.04,(256,n)).astype(np.float32)
            frames[0]=0
            frames[1]=np.nextafter(np.float32(0),np.float32(1))
            frames[2,::2]=0
            for x in frames:
                z=signal.stft(x,fs=48000,window='hann',nperseg=n,
                    noverlap=n-128,boundary=None,padded=True)[2][:,0]
                y=s.transform(x)
                np.testing.assert_array_equal(y.view(np.uint32),z.view(np.uint32))

    def test_exact_profiles(self):
        raw=fixture(); events=[event(9600),event(15000)]
        for profile in ('standard','strong'):
            a,old,first=replay(SharedCompactStream,raw,events,512,profile)
            self.assertTrue(np.any(a!=raw))
            for chunk in (137,512):
                b,new,other=replay(FixedCompactStream,raw,events,chunk,profile)
                np.testing.assert_array_equal(a,b)
                self.assertEqual(old.nonzero_weights,new.nonzero_weights)
                self.assertEqual(old.residual_changed,new.residual_changed)
                self.assertEqual(old.shared.produced,new.shared.produced)
                if chunk==512:self.assertEqual(first,other)

    def test_terminal_and_dry(self):
        for n in (0,1,239,511,512,1023,1024,1025,1919,1920,1921):
            raw=fixture(n)
            y,s,_=replay(FixedCompactStream,raw,[],137)
            np.testing.assert_array_equal(raw,y)
            s.shared.check()

    def test_paced_exact(self):
        raw=fixture(); events=[(9600,event(9600)),(15000,event(15000))]
        a=Clock(); b=Clock()
        x,rx=paced(raw,SharedCompactStream(ORIGIN),events,clock=a.read,sleep=a.sleep)
        y,ry=paced(raw,FixedCompactStream(ORIGIN),events,clock=b.read,sleep=b.sleep)
        np.testing.assert_array_equal(x,y)
        self.assertEqual(rx,ry)

if __name__=='__main__': unittest.main()
