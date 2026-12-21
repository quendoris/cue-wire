import sys
from pathlib import Path
import unittest
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_acoustic_session as a
import cuewire_session as s

MIC="alsa_input.test"
def row(kind,i,**p):
    return {"type":"PipeWire:Interface:"+kind,"id":i,"info":{"props":p}}
def fixture():
    return [
        row("Client",10,**{"pipewire.sec.pid":100}),
        row("Client",11,**{"pipewire.sec.pid":100}),
        row("Node",1,**{"node.name":MIC,"media.class":"Audio/Source"}),
        row("Node",2,**{"node.name":a.SOURCE,"media.class":"Audio/Source","client.id":10,"node.virtual":True}),
        row("Node",3,**{"node.name":a.CAPTURE,"media.class":"Stream/Input/Audio","client.id":11}),
        {"type":"PipeWire:Interface:Link","info":{"output-node-id":1,"input-node-id":3}}
    ]

class AcousticSessionTests(unittest.TestCase):
    def test_owned_graph_separate_clients(self):
        g=fixture()
        self.assertTrue(a.own_nodes(g,MIC,{100}))
        self.assertFalse(a.own_nodes(g,MIC,{101}))
        g[1]["info"]["props"]["pipewire.sec.pid"]=101
        self.assertFalse(a.own_nodes(g,MIC,{100}))
    def test_no_wrong_or_duplicate_route(self):
        g=fixture()
        self.assertFalse(a.own_nodes(g[:-1],MIC,{100}))
        self.assertFalse(a.own_nodes(g+[g[3]],MIC,{100}))
        g.append({"type":"PipeWire:Interface:Link","info":{"output-node-id":2,"input-node-id":3}})
        self.assertFalse(a.own_nodes(g,MIC,{100}))
    def test_refuse_unscoped_before_devices(self):
        with patch.object(s,"scope_active",return_value=False),patch.object(a,"graph",side_effect=AssertionError("must not inspect graph")):
            with self.assertRaisesRegex(RuntimeError,"requires owned"):
                with a.launch(MIC,"/nonexistent","/nonexistent"):pass
    def test_f_exit_during_mixer_startup(self):
        f=MagicMock();f.poll.return_value=1
        mixer=MagicMock()
        with self.assertRaisesRegex(s.SessionError,"F preprocessing exited"):
            s.wait_live(mixer,a.SOURCE,"sink",acoustic_child=f)
        mixer.poll.assert_not_called()
    def test_acoustic_runtime_failure_even_if_mixer_also_exits(self):
        bridge,mixer=MagicMock(),MagicMock()
        bridge.poll.return_value=mixer.poll.return_value=None
        self.assertTrue(s.runtime_alive(mixer,bridge))
        self.assertTrue(s.runtime_alive(mixer,None))
        bridge.poll.return_value=1
        for code in (None,2):
            mixer.poll.return_value=code
            with self.assertRaisesRegex(s.SessionError,r"Acoustic bridge exited \(1\).*acoustic\.log"):
                s.runtime_alive(mixer,bridge)
        bridge.poll.return_value=None
        self.assertFalse(s.runtime_alive(mixer,bridge))
        self.assertFalse(s.runtime_alive(mixer,None))
    def test_cli_no_implicit_acoustic(self):
        for args in (["--run","--acoustic"],["--run","--acoustic-python","/x"],["--check","--acoustic"]):
            with self.subTest(args=args),patch.object(s,"refuse_existing",side_effect=AssertionError("no scope")):
                self.assertNotEqual(s.main(args),0)

if __name__=="__main__":unittest.main()
