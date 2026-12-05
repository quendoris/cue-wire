"""Real-envelope rendering and read-only Diagnostics regression tests."""
from array import array
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_tui as ui
import cuewire_workspace as w
import cuewire_meters as m
import cuewire_diagnostics as d
import cuewire_tui_live as live


class DiagnosticsTests(unittest.TestCase):
    def test_exact_peak_bins_not_averaged_amplitudes(self):
        values=array("f",[0.0]*m.WINDOW)
        for i in range(5):
            values[i*m.ENVELOPE_SAMPLES]=-(i+1)/8
        self.assertEqual(m.measure(values.tobytes(),1).envelope,
                         (.125,.25,.375,.5,.625))

    def test_fixed_duration_right_aligned_and_peak_preserving(self):
        self.assertEqual(d.columns((.1,.2,.9),300)[-4:],(None,.1,.2,.9))
        self.assertEqual(d.columns((.1,.2,.9),1),(.9,))
        self.assertEqual(d.columns((),3),(None,None,None))
        self.assertEqual(len(d.columns((.1,),600)),600)

    def test_braille_geometry_and_fixed_scale(self):
        self.assertEqual(d.masks((1.0,)*300,3,2),((255,)*3,)*2)
        self.assertEqual(d.masks((0.,)*300,3,2),((0,)*3,)*2)
        self.assertEqual(d.masks((),3,2),((0,)*3,)*2)
        self.assertEqual(d.extent(.001,20),0)
        self.assertGreater(d.extent(.1,20),d.extent(.01,20))
        self.assertEqual(d.extent(2.,20),20)

    def test_background_preserved_and_no_pixels_outside_plot(self):
        canvas=ui.Canvas(30,12,0.)
        before=[[c.bg for c in row] for row in canvas.cells]
        outside=canvas.cells[1][1].char
        d.wave(canvas,3,3,9,5,(.5,)*300,(238,105,108))
        self.assertEqual(before,[[c.bg for c in row] for row in canvas.cells])
        self.assertEqual(canvas.cells[1][1].char,outside)
        self.assertTrue(any(0x2800<ord(c.char)<=0x28ff
                            for row in canvas.cells[3:8] for c in row[3:12]))

    def test_diagnostic_tab_has_no_demo_capture_or_fictional_data(self):
        model=ui.Model()
        work=w.Workspace(model)
        with patch.object(m,"Meters",side_effect=AssertionError("no capture")):
            work.switch(5)
            work.command("meters on")
            canvas,_=w.paint(work,100,32)
        self.assertIn("[Diagnostics]",canvas.plain())
        self.assertIn("normalization OFF",canvas.plain())
        self.assertIn("VOICE / RAW INPUT",canvas.plain())
        self.assertIsNone(work.meters)

    def test_real_plots_keep_dock_and_mixer_separate(self):
        model=ui.LiveModel(managed=True)
        model.report=live.LiveReport(True,"ready",mic="mic",
                                     virtual_source="cuewire.microphone.1")
        work=w.Workspace(model)
        work.switch(5)
        probe=MagicMock()
        probe.current.return_value=(m.Level(.1,.2,0,1,frame_peaks=(.2,)*100),
                                    m.Level(.2,.4,0,1,frame_peaks=(.4,)*100))
        work.meters=probe
        for width,height in ((68,23),(80,24),(100,32),(130,42)):
            for focus in ("window","command"):
                model.focus=focus
                original,geo=ui.paint(model,width,height)
                canvas,newgeo=w.paint(work,width,height)
                self.assertEqual(geo,newgeo)
                self.assertEqual(canvas.cells[geo.dock.y:],original.cells[geo.dock.y:])
                if geo.adequate:
                    self.assertNotIn("GAIN /",canvas.plain())
                    self.assertIn("MUSIC / SEND",canvas.plain())
                    self.assertTrue(any(0x2800<ord(c.char)<=0x28ff
                                        for row in canvas.cells[4:geo.dock.y]
                                        for c in row))
        work.switch(4)
        probe.close.assert_called_once()
        self.assertIsNone(work.meters)
        self.assertIn("NUMPAD",w.paint(work,100,32)[0].plain())


if __name__=="__main__":
    unittest.main()
