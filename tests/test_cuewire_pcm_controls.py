"""M8.3a protocol and graph regressions; no physical audio or PipeWire."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
sys.path.insert(0,str(ROOT/"src"))
import cuewire_console as protocol
import cuewire_pcm_controls as controls
import pcm_graph

REPORT=("OK pcm=experimental voice=10000 local=4500 send=3500 master=8000 "
        "effective=1.000000,0.450000,0.350000,0.800000 clock=4800 underruns=0")

def node(i,n,c,s):
    return {"type":"PipeWire:Interface:Node","id":i,
            "info":{"props":{"node.name":n,"media.class":c,"object.serial":s}}}

def link(a,b):
    return {"type":"PipeWire:Interface:Link",
            "info":{"output-node-id":a,"input-node-id":b}}

class PCMTests(unittest.TestCase):
    def test_allowlist(self):
        self.assertEqual(protocol.operator_command("gain local 5000"),
                         ("remote","gain local 5000"))
        for x in ("gain voice 10001","gain voice -1","gain os 20",
                  "gain send 50; quit","gain local 1.2","gain master 0\nquit"):
            with self.assertRaises(protocol.ConsoleError):
                protocol.operator_command(x)

    def test_report_requires_exact_fields_and_bounds(self):
        r=controls.parse(REPORT)
        self.assertEqual(r.targets,(10000,4500,3500,8000))
        self.assertEqual(r.effective,(1.,.45,.35,.8))
        self.assertEqual(r.clock,4800)
        for x in (REPORT.replace("10000","10001"),
                  REPORT.replace("0.450000","1.450000"),
                  REPORT.replace("clock=4800","clock=-1"),
                  REPORT+" extra=1","ERROR PCM gains unavailable in RAW"):
            with self.assertRaises(protocol.ConsoleError):
                controls.parse(x)

    def test_ack_and_readback(self):
        with patch.object(protocol,"request",side_effect=[
            "OK gain local target=5000",
            REPORT.replace("local=4500","local=5000")]) as request:
            self.assertEqual(controls.set_gain(1,5000).targets[1],5000)
            self.assertEqual(request.call_args_list[0].args,("gain local 5000",))
            self.assertEqual(request.call_args_list[1].args,("gains",))
        with patch.object(protocol,"request",return_value="OK unrelated"):
            with self.assertRaises(protocol.ConsoleError):
                controls.set_gain(1,5000)

    def test_graph_refuses_foreign_mix_input_and_wrong_monitor(self):
        names=["mic","mix","monitor","capture","send","local"]
        g=[node(1,"mic","Audio/Source","101"),node(2,"mix","Audio/Sink","102"),
           node(3,"monitor","Audio/Sink","103"),
           node(4,"capture","Stream/Input/Audio","104"),
           node(5,"send","Stream/Output/Audio","105"),
           node(6,"local","Stream/Output/Audio","106"),
           link(1,4),link(5,2),link(6,3)]
        serials=["101","102","103"]
        pcm_graph.verify(g,names,serials)
        for bad in (g+[link(1,2)],g[:-1]+[link(6,2)],g[:-1],
                    g+[node(7,"mic","Audio/Source","107")]):
            with self.assertRaises(ValueError):
                pcm_graph.verify(bad,names,serials)
        with self.assertRaises(ValueError):
            pcm_graph.verify(g,names,["999","102","103"])

if __name__=="__main__":
    unittest.main()
