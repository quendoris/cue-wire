import sys
from pathlib import Path
from typing import NamedTuple
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from voice_m92_acoustic_mask import AcousticMaskStream, FRAME, LOOKAHEAD, SCALE

class Row(NamedTuple):
    end_sample: int
    rms: float
    background: float | None
    threshold: float | None
    transient: bool | None

def row(i,v):
    return Row((i+1)*FRAME,2. if v else 0.,None if v is None else .1,None if v is None else 1.,v)

def run(values):
    s=AcousticMaskStream();blocks=[]
    for i,v in enumerate(values):blocks.extend(s.push(row(i,v)))
    blocks.extend(s.finish())
    assert [b.start for b in blocks]==list(range(0,len(values)*FRAME,FRAME))
    return s,np.concatenate([b.mask for b in blocks])

class MaskTests(unittest.TestCase):
    def test_exact_single_onset(self):
        values=[False]*100+[True]*8+[False]*100
        s,y=run(values);p=4800;x=np.arange(len(y));lo=p-144;hi=p+1680
        expected=SCALE*np.clip(np.minimum((x-lo)/144,(hi-1-x)/384),0.,1.)
        np.testing.assert_array_equal(y,expected);self.assertEqual(s.onsets,1)
        self.assertLessEqual(s.high_water,89)

    def test_unknown_and_sustained(self):
        s,y=run([None]*5+[True]*30+[False]+[True]*10+[False]*70)
        self.assertEqual(s.onsets,0);self.assertFalse(np.any(y))
        s,y=run([False]*100+[True]+[None]*2+[False]*100)
        self.assertEqual(s.onsets,1);self.assertFalse(np.any(y[101*48:103*48]))

    def test_latency_and_eof(self):
        s=AcousticMaskStream()
        for i in range(24):self.assertEqual(s.push(row(i,False)),[])
        self.assertEqual(s.push(row(24,False))[0].start,0)
        s,y=run([False]*100+[True]+[False]*5)
        self.assertFalse(np.any(y[-LOOKAHEAD:]))
        with self.assertRaises(RuntimeError):s.push(row(106,False))
        with self.assertRaises(RuntimeError):s.advance(1,[])

    def test_dense_bound_and_validation(self):
        s,y=run([False,False,True]*5000)
        self.assertEqual(s.onsets,5000);self.assertLessEqual(s.high_water,89)
        self.assertGreaterEqual(y.min(),0);self.assertLessEqual(y.max(),SCALE)
        s=AcousticMaskStream()
        with self.assertRaises(ValueError):s.push(row(1,False))
        with self.assertRaises(ValueError):s.push(Row(48,0.,.1,1.,True))

if __name__=='__main__':unittest.main()
