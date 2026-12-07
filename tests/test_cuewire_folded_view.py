import math
import struct
from array import array
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_meters as m
import cuewire_diagnostics as d
import cuewire_scope_view as scope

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

    def test_three_layer_geometry(self):
        self.assertEqual(d.edge_window(0),1.)
        self.assertAlmostEqual(d.edge_window(1),.06)
        self.assertGreater(d.edge_window(.7),d.edge_window(.9))
        rows=d.layer_masks((.25,)*288,20,30)
        self.assertEqual(len(rows),30)
        def swap(v):return ((v&1)<<3)|((v&2)<<3)|((v&4)<<3)|((v&64)<<1)|((v&8)>>3)|((v&16)>>3)|((v&32)>>3)|((v&128)>>1)
        for row in rows:self.assertEqual(row,tuple(swap(v) for v in row[::-1]))
        edge=[i for i,row in enumerate(rows) if row[0]]
        center=[i for i,row in enumerate(rows) if row[9]]
        self.assertGreater(min(edge),max(center))
        self.assertEqual(d.layer_masks((),2,2),((0,0),(0,0)))

    def test_scope_read_only_protocol(self):
        field=lambda v:struct.pack(">f",v).hex()*96
        a=scope.parse("OK scope-v1 576 "+field(-.25)+" "+field(.125))
        self.assertEqual(a.voice,(-.25,)*96)
        self.assertEqual(a.music,(.125,)*96)
        for reply in ("ERROR scope warming","OK scope-v1 575 "+field(0.)+" "+field(0.),
                      "OK scope-v1 576 "+field(float("nan"))+" "+field(0.),
                      "OK scope-v1 576 "+field(2.)+" "+field(0.),
                      "OK scope-v1 576 00 "+field(0.)):
            with self.assertRaises(ValueError):scope.parse(reply)

    def test_mirror_and_signed_scale(self):
        a=d.folded_masks((-.5,.25,.75),7,5)
        def swap(v):return ((v&1)<<3)|((v&2)<<3)|((v&4)<<3)|((v&64)<<1)|((v&8)>>3)|((v&16)>>3)|((v&32)>>3)|((v&128)>>1)
        for row in a:self.assertEqual(row,tuple(swap(v) for v in row[::-1]))
        self.assertNotEqual(d.folded_masks((.5,),5,5),d.folded_masks((-.5,),5,5))
        self.assertEqual(d.folded_masks((),2,2),((0,0),(0,0)))

if __name__=="__main__":unittest.main()
