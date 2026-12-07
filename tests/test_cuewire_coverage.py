import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_coverage as c

def swap(v):
    return ((v&7)<<3)|((v&56)>>3)|((v&64)<<1)|((v&128)>>1)

class CoverageTests(unittest.TestCase):
    def test_zero_and_missing_have_no_dots(self):
        for row in c.coverage((0.,)*96,(),(0.,)*288,31,17):
            self.assertTrue(all(cell==(0,None) for cell in row))
    def test_extent_is_even_and_tapered(self):
        p=c.profile((.1,)*96,31)
        self.assertEqual(p,p[::-1])
        self.assertGreater(p[30],10*p[0])
        self.assertEqual(p,c.profile((-.1,)*96,31))
        self.assertLess(c.profile((.01,)*96,31)[30],p[30])
    def test_mask_symmetric_on_both_axes(self):
        p=c.profile((.1,.02,.4,.03),31)
        for outline in (False,True):
            m=c.mask(p,31,17,outline=outline)
            for row in m:self.assertEqual(row,tuple(swap(v) for v in row[::-1]))
            flip=lambda v:sum(c.DOTS[x][3-y] for x in range(2) for y in range(4) if v&c.DOTS[x][y])
            self.assertEqual(m,tuple(tuple(flip(v) for v in row) for row in m[::-1]))
    def test_overlap_and_gold_are_real_masks(self):
        a=(.1,)*96;b=(.2,)*96;out=(.3,)*96
        only=c.coverage(a,(),(),31,17)
        self.assertTrue(all(color==c.RED for row in only for bits,color in row if bits))
        both=c.coverage(a,a,(),31,17)
        self.assertTrue(all(color==c.PURPLE for row in both for bits,color in row if bits))
        masks=[c.mask(c.profile(s,31),31,17,outline=i==2) for i,s in enumerate((a,b,out))]
        for y,row in enumerate(c.coverage(a,b,out,31,17)):
            for x,(bits,color) in enumerate(row):
                v,m,o=[z[y][x] for z in masks]
                self.assertEqual(bits,v|m|o)
                if o:self.assertEqual(color,c.GOLD)
        self.assertGreater(sum(v.bit_count() for row in masks[0] for v in row),
                           sum(v.bit_count() for row in masks[2] for v in row))
    def test_invalid(self):
        with self.assertRaises(ValueError):c.profile((float("nan"),),4)
        with self.assertRaises(ValueError):c.mask((.5,),4,3)

if __name__=="__main__":unittest.main()
