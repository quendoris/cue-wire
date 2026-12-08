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

    def test_current_frame_retains_exact_1ms_peaks(self):
        samples=array("f",[0.0]*m.WINDOW)
        for i in range(100):
            samples[i*m.FRAME_BIN_SAMPLES+47]=-(i+1)/128
        level=m.measure(samples.tobytes(),3.)
        self.assertEqual(level.frame_peaks,tuple(i/128 for i in range(1,101)))
        self.assertEqual(level.envelope,tuple(i/128 for i in range(20,101,20)))
        self.assertEqual(level.peak,100/128)

    def test_latest_frame_uses_full_width_without_scroll_or_padding(self):
        self.assertEqual(d.frame_columns((.125,.5,.25,1.),2),(.5,1.))
        self.assertEqual(d.frame_columns((.125,.5),4),(.125,.125,.5,.5))
        self.assertEqual(d.frame_columns((),4),())
        self.assertEqual(d.frame_columns((1.,),0),())
        self.assertEqual(d.frame_columns((.5,)*100,137),(.5,)*137)

    def test_stationary_frame_geometry_full_scale_and_silence(self):
        for width,height in ((1,1),(7,3),(60,14),(124,24)):
            with self.subTest(width=width,height=height):
                self.assertEqual(d.frame_masks((1.,)*100,width,height),
                                 ((255,)*width,)*height)
                self.assertEqual(d.frame_masks((0.,)*100,width,height),
                                 ((0,)*width,)*height)
                self.assertEqual(d.frame_masks((),width,height),
                                 ((0,)*width,)*height)
                low=d.frame_masks((.03,)*100,width,height)
                high=d.frame_masks((.8,)*100,width,height)
                self.assertTrue(all(a&b==a for ra,rb in zip(low,high)
                                    for a,b in zip(ra,rb)))

    def test_fixed_frame_time_axis_and_local_transient(self):
        first=d.frame_masks((1.,0.,0.,0.),8,4)
        last=d.frame_masks((0.,0.,0.,1.),8,4)
        self.assertTrue(all(row[:2]==(255,255) and row[2:]==(0,)*6
                            for row in first))
        self.assertTrue(all(row[:-2]==(0,)*6 and row[-2:]==(255,255)
                            for row in last))

    def test_standing_wave_only_draws_actual_output_mask_and_preserves_bg(self):
        canvas=ui.Canvas(40,18,0.)
        original=[[c.bg for c in row] for row in canvas.cells]
        d.standing_wave(canvas,3,3,12,10,(.5,)*100)
        self.assertEqual(original,[[c.bg for c in row] for row in canvas.cells])
        expected=d.frame_masks((.5,)*100,12,10)
        for y,row in enumerate(canvas.cells):
            for x,c in enumerate(row):
                if 3<=y<13 and 3<=x<15 and expected[y-3][x-3]:
                    self.assertEqual(c.char,chr(0x2800+expected[y-3][x-3]))
                    self.assertGreater(c.fg[0],c.fg[2])
                else:
                    self.assertFalse(0x2800<ord(c.char)<=0x28ff)

    def test_no_output_never_substitutes_raw_input_or_cue_state(self):
        model=ui.LiveModel(managed=True)
        model.report=live.LiveReport(True,"ready",active_cue="Some(4)")
        work=w.Workspace(model)
        work.switch(5)
        probe=MagicMock()
        probe.current.return_value=(m.Level(.9,1.,0,1,frame_peaks=(1.,)*100),None)
        work.meters=probe
        canvas,_=w.paint(work,100,32)
        self.assertIn("NO FRESH PCM",canvas.plain())
        self.assertIn("waiting for fresh output PCM",canvas.plain())
        self.assertFalse(any(0x2800<ord(c.char)<=0x28ff
                             for row in canvas.cells for c in row))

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
                original,geo=ui.paint(model,width,height,workspace_nav=True)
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
        mixer,geo=w.paint(work,100,32)
        original,_=ui.paint(model,100,32,workspace_nav=True)
        self.assertIn("NOW PLAYING",mixer.plain())
        self.assertIn("GAIN /",mixer.plain())
        self.assertNotIn("NUMPAD / CUE STATE",mixer.plain())
        self.assertNotIn("MUSIC / SEND",mixer.plain())
        self.assertEqual(mixer.cells[geo.dock.y:],original.cells[geo.dock.y:])


if __name__=="__main__":
    unittest.main()
