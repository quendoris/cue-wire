"""Synthetic PCM and workspace metering tests; no hardware or recordings."""
from array import array
from collections import deque
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_meters as m
import cuewire_tui as ui
import cuewire_workspace as w
import cuewire_tui_live as live


def pcm(values):
    return array("f",values).tobytes()


def node(i,name,serial,media_class="Audio/Source"):
    return {"type":"PipeWire:Interface:Node","id":i,
            "info":{"props":{"node.name":name,"object.serial":serial,
                             "media.class":media_class}}}


def link(origin,destination):
    return {"type":"PipeWire:Interface:Link",
            "info":{"output-node-id":origin,"input-node-id":destination}}


class MeterTests(unittest.TestCase):
    def test_silence_is_real_zero_not_unavailable(self):
        value=m.measure(pcm([0]*m.WINDOW),1.)
        self.assertEqual((value.rms,value.peak,value.full_scale),(0,0,0))
        self.assertEqual(m.label(value.rms),"-inf")
        self.assertEqual(m.bar(value,20),"─"*20)
        self.assertEqual(m.bar(None,20)," "*20)

    def test_exact_constant_and_sine_rms(self):
        value=m.measure(pcm([.5]*m.WINDOW),1.)
        self.assertEqual((value.rms,value.peak),(.5,.5))
        self.assertAlmostEqual(m.dbfs(.5),-6.0205999)
        tone=[.5*math.sin(2*math.pi*1000*i/m.RATE)
              for i in range(m.WINDOW)]
        value=m.measure(pcm(tone),2.)
        self.assertAlmostEqual(value.rms,.5/math.sqrt(2),places=7)
        self.assertAlmostEqual(value.peak,.5,places=7)

    def test_full_scale_and_overrange_are_counted_without_clamping(self):
        value=m.measure(pcm([1.,-1.,1.25]+[0.]*(m.WINDOW-3)),1.)
        self.assertEqual(value.full_scale,3)
        self.assertEqual(value.peak,1.25)
        self.assertGreater(m.dbfs(value.peak),0)
        self.assertEqual(len(m.bar(value,10)),10)

    def test_invalid_window_and_nonfinite_rejected(self):
        with self.assertRaises(m.MeterError):
            m.measure(b"123",0.)
        for x in (float("nan"),float("inf")):
            with self.assertRaises(m.MeterError):
                m.measure(pcm([x]*m.WINDOW),0.)

    def test_capture_is_raw_stdout_and_explicit_serial_no_fallback(self):
        cmd=m.capture_command("127","cuewire.meter.test.0")
        self.assertEqual(cmd[0],"pw-record")
        self.assertEqual(cmd[-1],"-")
        self.assertIn("--raw",cmd)
        self.assertIn("--target=127",cmd)
        self.assertIn("--format=f32",cmd)
        self.assertIn('"node.dont-fallback":true'," ".join(cmd))
        self.assertIn('"node.dont-reconnect":true'," ".join(cmd))
        self.assertIn('"node.dont-move":true'," ".join(cmd))
        with self.assertRaises(m.MeterError):
            m.capture_command("auto","test")

    def test_source_identity_and_actual_incoming_link(self):
        graph=[node(12,"real.mic",123),
               node(15,"cuewire.meter.a",456,"Stream/Input/Audio"),
               link(12,15)]
        self.assertEqual(m.source(graph,"real.mic"),(12,"123"))
        self.assertTrue(m.linked(graph,12,"123","cuewire.meter.a"))
        self.assertFalse(m.linked(graph,12,"123","missing"))
        self.assertFalse(m.linked(graph,12,"999","cuewire.meter.a"))
        self.assertFalse(m.linked(graph+[link(44,15)],12,"123","cuewire.meter.a"))
        with self.assertRaises(m.MeterError):
            m.source(graph+[node(13,"real.mic",124)],"real.mic")
        with self.assertRaises(m.MeterError):
            m.source(graph,"cuewire.meter.a")

    def test_partial_pipe_reads_and_stale_data(self):
        tap=m.Tap.__new__(m.Tap)
        tap.child=MagicMock()
        tap.child.poll.return_value=None
        tap.pending=bytearray()
        tap.history=deque(maxlen=m.HISTORY_BINS)
        tap.level=None
        raw=pcm([.25]*m.WINDOW)
        with patch.object(m.os,"read",side_effect=[raw[:31],raw[31:],BlockingIOError()]):
            self.assertFalse(tap.pump(1.))
            self.assertTrue(tap.pump(1.1))
            self.assertFalse(tap.pump(1.2))
        self.assertEqual(tap.current(1.2).peak,.25)
        self.assertIsNone(tap.current(3.))
        self.assertEqual(len(tap.pending),0)

    def test_demo_and_standalone_live_cannot_start_taps(self):
        for model in (ui.Model(),ui.LiveModel()):
            with patch.object(m,"Meters",side_effect=AssertionError("capture forbidden")):
                work=w.Workspace(model)
                self.assertTrue(work.command("meters on"))
                self.assertIsNone(work.meters)
                self.assertIn("REFUSED",model.feed[-1])

    def test_meter_view_keeps_dock_and_unavailable_music(self):
        model=ui.LiveModel(managed=True)
        model.report=live.LiveReport(True,"ok",mic="real.mic",
                                     virtual_source="cuewire.microphone.1")
        work=w.Workspace(model)
        work.switch(5)
        probe=MagicMock()
        probe.current.return_value=(m.Level(.1,.2,0,1),m.Level(.2,.4,0,1))
        probe.histories.return_value=((.2,)*30,(.4,)*30)
        work.meters=probe
        original,geo=ui.paint(model,100,32)
        rendered,newgeo=w.paint(work,100,32)
        self.assertEqual(newgeo,geo)
        self.assertEqual(rendered.cells[geo.dock.y:],original.cells[geo.dock.y:])
        shown=rendered.plain()
        self.assertIn("VOICE / RAW INPUT",shown)
        self.assertIn("MUSIC / SEND (not isolated)  |  N/A",shown)
        self.assertIn("VIRTUAL MIC / ACTUAL OUTPUT",shown)
        work.switch(0)
        probe.close.assert_called_once()
        self.assertIsNone(work.meters)

    def test_engine_loss_stops_capture(self):
        model=ui.LiveModel(managed=True)
        model.report=live.LiveReport(False,"offline")
        work=w.Workspace(model)
        probe=MagicMock()
        work.meters=probe
        self.assertTrue(work.tick(1.))
        probe.close.assert_called_once()
        self.assertIsNone(work.meters)


if __name__=="__main__":
    unittest.main()
