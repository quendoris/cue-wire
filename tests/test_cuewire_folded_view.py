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
    def test_display_gain_preserves_sign_and_order(self):
        scale=d.folded_display_amplitude
        self.assertEqual(scale(0.),0.)
        self.assertEqual(scale(1.),1.)
        self.assertEqual(scale(-1.),-1.)
        self.assertEqual(scale(2.),1.)
        self.assertEqual(scale(-2.),-1.)
        for value in (.0001,.001,.005,.015,.1,.5):
            self.assertEqual(scale(-value),-scale(value))
            self.assertGreater(scale(value),value)
        self.assertGreater(scale(10**(-36.3/20)),.39)
        self.assertLess(scale(10**(-36.3/20)),.42)
        self.assertLess(scale(.1),scale(.5))

    def test_quiet_signal_uses_visible_height(self):
        h=20
        masks=d.folded_masks((.015,-.015),10,h)
        occupied=[i for i,row in enumerate(masks) if any(row)]
        self.assertGreaterEqual(max(occupied)-min(occupied),7)

    def test_mirror_and_signed_scale(self):
        a=d.folded_masks((-.5,.25,.75),7,5)
        def swap(v):return ((v&1)<<3)|((v&2)<<3)|((v&4)<<3)|((v&64)<<1)|((v&8)>>3)|((v&16)>>3)|((v&32)>>3)|((v&128)>>1)
        for row in a:self.assertEqual(row,tuple(swap(v) for v in row[::-1]))
        self.assertNotEqual(d.folded_masks((.5,),5,5),d.folded_masks((-.5,),5,5))
        self.assertEqual(d.folded_masks((),2,2),((0,0),(0,0)))

if __name__=="__main__":unittest.main()
