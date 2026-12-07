import math
from array import array
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_meters as m
import cuewire_diagnostics as d

class FoldTests(unittest.TestCase):
    def test_signed_constant_and_silence(self):
        for v in (-.5,0.,.5):
            z=m.measure(array("f",[v]*m.WINDOW).tobytes(),0)
            self.assertTrue(z.folded)
            self.assertTrue(all(x==v for x in z.folded))
    def test_real_tone_window(self):
        for phase in (0.,.6,1.5):
            x=array("f",(.5*math.cos(2*math.pi*440*i/48000+phase) for i in range(m.WINDOW)))
            y=m.folded_frame(x)
            self.assertTrue(150<=len(y)<=300)
            self.assertGreater(max(y),.49)
            self.assertLess(min(y),-.49)
    def test_mirror_and_signed_scale(self):
        a=d.folded_masks((-.5,.25,.75),7,5)
        def swap(v):return ((v&1)<<3)|((v&2)<<3)|((v&4)<<3)|((v&64)<<1)|((v&8)>>3)|((v&16)>>3)|((v&32)>>3)|((v&128)>>1)
        for row in a:self.assertEqual(row,tuple(swap(v) for v in row[::-1]))
        self.assertNotEqual(d.folded_masks((.5,),5,5),d.folded_masks((-.5,),5,5))
        self.assertEqual(d.folded_masks((),2,2),((0,0),(0,0)))

if __name__=="__main__":unittest.main()
