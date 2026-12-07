import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m92_wave import fold_pcm16


class WaveTests(unittest.TestCase):
    def test_exact_extrema_and_symmetry(self):
        x=np.array([-32768,32767,32767,-32768],dtype='<i2')
        y=fold_pcm16(x)
        self.assertEqual(y.dtype,np.dtype('int32'))
        np.testing.assert_array_equal(y,[65534,-65536])
        np.testing.assert_array_equal(y,fold_pcm16(x[::-1]))

    def test_even_projection_exact_and_odd_rejected(self):
        rng=np.random.default_rng(42)
        for n in (2,18,512,2048):
            x=rng.integers(-32768,32768,n,dtype=np.int16)
            original=x.astype(np.int32)
            y=fold_pcm16(x)
            np.testing.assert_array_equal(np.concatenate([y[::-1],y]),original+original[::-1])
        x=np.arange(1,257,dtype=np.int16)
        np.testing.assert_array_equal(fold_pcm16(np.concatenate([-x[::-1],x])),np.zeros(256,dtype=np.int32))

    def test_invalid_inputs(self):
        for x in ([],np.array([],dtype=np.int16),np.zeros(3,dtype=np.int16),np.zeros((2,2),dtype=np.int16),np.zeros(4,dtype=np.float32)):
            with self.assertRaises(ValueError):fold_pcm16(x)


if __name__=='__main__':unittest.main()
