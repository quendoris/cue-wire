import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m91_shadow import PatternVerifier


def ramp(a,n):
    return ((np.arange(n,dtype=np.int64)+a)%1021-510).astype('<i2').tobytes()


class PatternTests(unittest.TestCase):
    def test_fragmentation_and_phase(self):
        for phase in (0,1,510,1020):
            v=PatternVerifier()
            for a in range(0,8193,137):
                n=min(137,8193-a)
                v.push(a,ramp(phase+a,n))
            self.assertEqual(v.cursor,8193)
            self.assertEqual(v.phase,phase)

    def test_discontinuity_and_bad_data(self):
        for delta in (-1,1,1024):
            v=PatternVerifier();v.push(0,ramp(77,512))
            with self.assertRaises(RuntimeError):v.push(512,ramp(589+delta,512))
        for pcm in (b'',b'\0',np.array([511],dtype='<i2').tobytes(),bytes(1024)):
            with self.assertRaises(RuntimeError):PatternVerifier().push(0,pcm)
        with self.assertRaises(RuntimeError):PatternVerifier().push(1,ramp(0,1))

if __name__=='__main__':unittest.main()
