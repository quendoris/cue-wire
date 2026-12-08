"""Synthetic only; never touch actual input devices or a live engine."""
import sys
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_bind_editor as e
import cuewire_workspace as w
import cuewire_tui as ui
import cuewire_dynamic_hotkeys as h
import cuewire_console as protocol
import cuewire_keymap as k
import cuewire_session as session

class CaptureTests(unittest.TestCase):
    def test_selection_arms_and_enter_disarms(self):
        m=ui.LiveModel(managed=True)
        work=w.Workspace(m)
        with patch.object(e,"keypad_present",return_value=True):
            work.switch(2)
        ed=work.binding_editor
        ed.activate=None  # isolate capture from actual engine registration and disk
        ed.select((Path("/music/a.wav"),Path("/music/b.wav")))
        self.assertTrue(ed.binding)
        responses=["OK capture on","OK capture KP_4","OK capture KP_7","OK capture empty","OK capture off"]
        with patch.object(protocol,"request",side_effect=responses) as request:
            work.sync_capture()
            self.assertTrue(work.poll_capture(1.0))
            self.assertTrue(work.poll_capture(1.2))
            self.assertTrue(ed.binding)
            self.assertEqual(ed.groups,[])
            work.handle("ENTER")
            self.assertIsNone(work.capture_selection)
            self.assertFalse(ed.selected)
            self.assertEqual(ed.groups[0]["gesture"],["KP_4","KP_7"])
            self.assertEqual(len(ed.groups[0]["tracks"]),2)
            self.assertEqual([c.args[0] for c in request.call_args_list],
                ["capture on","capture-poll","capture-poll","capture-poll","capture off"])

    def test_leave_tab_clears_selection(self):
        m=ui.LiveModel(managed=True);work=w.Workspace(m)
        with patch.object(e,"keypad_present",return_value=True):work.switch(2)
        work.binding_editor.select((Path("/music/a.wav"),))
        with patch.object(protocol,"request",side_effect=["OK capture on","OK capture off"]), patch.object(w,"read_folder",return_value=""):
            work.sync_capture();work.handle("TAB")
        self.assertEqual(work.tab,3)
        self.assertIsNone(work.capture_selection)
        self.assertFalse(work.binding_editor.selected)

    def test_free_auto_and_explicit_switch(self):
        for available,expected in ((True,False),(False,True),(None,False)):
            with patch.object(e,"keypad_present",return_value=available):
                ed=e.Editor()
                self.assertEqual(ed.free,expected)
                ed.action("free");self.assertEqual(ed.free,not expected)
        with patch.object(e,"keypad_present",side_effect=AssertionError("demo probe")):
            self.assertFalse(e.Editor(allow_io=False).free)

    def test_managed_chord_routes_once_without_toggle_fallback(self):
        ident="2"*32
        with patch.object(h,"invocation",return_value=ident),patch.object(
            protocol,"request",return_value="OK captured") as request:
            self.assertEqual(h.dispatch(ident,"cue:4","KP_7"),0)
            request.assert_called_once_with("hotkey 4 single KP_7",timeout_seconds=.5)
        self.assertEqual(protocol.operator_command("capture on"),("remote","capture on"))
        with self.assertRaises(protocol.ConsoleError):protocol.operator_command("hotkey 4 single KP_7;quit")

    def test_enter_without_selection_opens_dock(self):
        m=ui.Model();work=w.Workspace(m);work.switch(2)
        work.handle("ENTER")
        self.assertEqual(m.focus,"command")
        work.handle("ESC")
        self.assertEqual(m.focus,"window")

    def test_single_enter_activates_then_saves_and_refusal_keeps_selection(self):
        with tempfile.TemporaryDirectory() as d:
            audit=Path(d)/"audit";audit.mkdir(mode=0o700)
            with patch.object(k,"DIRECTORY",audit),patch.object(e,"PROFILE",audit/"groups.json"),patch.object(e,"keypad_present",return_value=True):
                ed=e.Editor()
                p=Path("/music/a.wav")
                ed.select((p,));ed.captured("KP_4")
                self.assertEqual(ed.groups,[])
                self.assertFalse(e.PROFILE.exists())
                def reject(*args):raise ValueError("Track not prepared")
                ed.activate=reject
                ed.handle("ENTER")
                self.assertEqual(ed.selected,{p})
                self.assertEqual(ed.pending,["KP_4"])
                self.assertFalse(e.PROFILE.exists())
                with patch.object(ed,"activate") as apply:
                    ed.handle("ENTER")
                    apply.assert_called_once_with([{"gesture":["KP_4"],"tracks":[str(p)]}],"KP_Decimal")
                self.assertFalse(ed.selected)
                self.assertFalse(ed.dirty)
                self.assertEqual(e.load()[0],ed.active_groups)
                self.assertEqual(ed.message,"Active / saved")

    def test_prepared_group_map_rejects_unknown_paths_and_unregistered_keys(self):
        m=ui.LiveModel(managed=True)
        work=w.Workspace(m,("0=/music/a.wav","1=/music/b.wav"))
        rows=[{"description":h.PREFIX+"1"*32+" cue:0"}]
        with patch.object(h,"invocation",return_value="2"*32),patch.object(h,"bindings",return_value=rows),patch.object(h,"verification",return_value=[]),patch.object(k,"read_profile",return_value=k.defaults()),patch.object(protocol,"request",return_value="OK groups applied") as req:
            work.activate_groups([{"gesture":["KP_4"],"tracks":["/music/a.wav","/music/b.wav"]}],"KP_Decimal")
            req.assert_called_once_with("group-map KP_4=0,1",timeout_seconds=.5)
            for bad in ({"gesture":["KP_4"],"tracks":["/music/c.wav"]},{"gesture":["F8"],"tracks":["/music/a.wav"]}):
                with self.assertRaises(ValueError):work.activate_groups([bad],"KP_Decimal")
            self.assertEqual(req.call_count,1)
        groups=[{"gesture":["KP_4"],"tracks":["/a.wav"]},
                {"gesture":["KP_4","KP_7"],"tracks":["/b.wav"]}]
        self.assertEqual(e.validate(groups,"KP_Decimal",False),(groups,"KP_Decimal"))
        with self.assertRaises(ValueError):
            e.validate(groups+[{"gesture":["KP_4","KP_7"],"tracks":["/c.wav"]}],"KP_Decimal",False)
        with self.assertRaises(ValueError):
            e.validate(groups,"KP_4",False)

    def test_explicit_directory_preparation(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for name in ("B.wav","a.WAV"):
                (folder/name).write_bytes(b"RIFF"+bytes(4)+b"WAVE"+bytes(40))
            (folder/"link.wav").symlink_to(folder/"B.wav")
            self.assertEqual(session.directory_cues(d),[f"0={folder/'a.WAV'}",f"1={folder/'B.wav'}"])
            for i in range(9):
                (folder/f"{i}.wav").write_bytes(b"RIFF"+bytes(4)+b"WAVE"+bytes(40))
            prepared=session.directory_cues(d)
            self.assertEqual(len(prepared),11)
            self.assertTrue(prepared[-1].startswith("10="))
            self.assertEqual(session.parse_cues(prepared),prepared)
            with self.assertRaises(session.SessionError):session.parse_cues([f"512={folder/'B.wav'}"])

    def test_live_prepare_queue_only_publishes_acknowledged_tracks(self):
        m=ui.LiveModel(managed=True)
        work=w.Workspace(m,("0=/music/existing.wav",))
        p=Path("/music/Музыка.wav");q=Path("/music/Я.wav")
        with patch.object(protocol,"request",side_effect=["OK preparing 1","OK preparing 1","OK prepared 1","OK preparing 2","OK prepared 2"]) as req:
            with self.assertRaisesRegex(ValueError,"Preparing 2"):
                work.request_preparation([q,p])
            self.assertEqual(work.running_cues,{0:Path("/music/existing.wav")})
            self.assertFalse(work.poll_preparation(1.0))
            self.assertTrue(work.poll_preparation(1.3))
            self.assertEqual(work.running_cues[1],p)
            self.assertTrue(work.poll_preparation(1.6))
            self.assertEqual(work.running_cues[2],q)
            self.assertIsNone(work.prepare_current)
            self.assertFalse(work.prepare_queue)
            self.assertEqual(req.call_args_list[0].args[0],f"prepare-track 1 {str(p).encode('utf-8').hex()}")
            self.assertEqual(req.call_args_list[3].args[0],f"prepare-track 2 {str(q).encode('utf-8').hex()}")

    def test_confirmed_selection_resumes_once_and_cancel_never_assigns(self):
        for cancelled in (False,True):
            m=ui.LiveModel(managed=True);work=w.Workspace(m)
            with patch.object(e,"keypad_present",return_value=True):work.switch(2)
            ed=work.binding_editor;ed.allow_io=False
            track=Path("/music/new.wav")
            calls=[]
            def activate(groups,stop):
                if track not in work.running_cues.values():
                    work.request_preparation([str(track)])
                calls.append(groups)
            ed.activate=activate
            ed.select((track,));ed.captured("KP_4")
            with patch.object(protocol,"request",side_effect=["OK preparing 0","OK prepared 0"]):
                ed.handle("ENTER")
                self.assertEqual(calls,[])
                if cancelled:ed.action("clear")
                self.assertTrue(work.poll_preparation(1.0))
            self.assertEqual(len(calls),0 if cancelled else 1)
            self.assertFalse(ed.selected)
            self.assertEqual(work.running_cues[0],track)

    def test_failed_prepare_clears_queue_without_publishing(self):
        m=ui.LiveModel(managed=True);work=w.Workspace(m,("511=/music/existing.wav",))
        with patch.object(protocol,"request",side_effect=["OK preparing 0","ERROR prepare 0: invalid WAV"]):
            with self.assertRaises(ValueError):work.request_preparation(["/music/a.wav","/music/b.wav"])
            self.assertTrue(work.poll_preparation(1.0))
        self.assertEqual(work.running_cues,{511:Path("/music/existing.wav")})
        self.assertFalse(work.prepare_queue)
        self.assertIsNone(work.prepare_current)
        self.assertFalse(m.terminated)

    def test_free_function_key_and_prepare_protocol(self):
        reader=ui.KeyReader()
        self.assertEqual(reader.feed(b"\x1bOP\x1b[19~"),["F1","F8"])
        ed=e.Editor(free=True,allow_io=False)
        ed.select((Path("/music/a.wav"),))
        ed.handle("F8");ed.handle("ENTER")
        self.assertEqual(ed.groups[0]["gesture"],["F8"])
        cmd="prepare-track 511 "+"/music/Музыка.wav".encode("utf-8").hex()
        self.assertEqual(protocol.operator_command(cmd),("remote",cmd))
        for bad in ("prepare-track 512 2f", "prepare-track 0 1", "prepare-track 0 2f;quit"):
            with self.assertRaises(protocol.ConsoleError):protocol.operator_command(bad)

    def test_arrows_and_command_caret(self):
        reader=ui.KeyReader()
        self.assertEqual(reader.feed(b"\x1bOA\x1bOB\x1bOC\x1bOD"),["UP","DOWN","RIGHT","LEFT"])
        m=ui.Model(focus="command",command="ac")
        ui.apply_key(m,"LEFT");ui.apply_key(m,"b")
        self.assertEqual(m.command,"abc")
        ui.apply_key(m,"BACKSPACE");self.assertEqual(m.command,"ac")
        ui.apply_key(m,"RIGHT");ui.apply_key(m,"d");self.assertEqual(m.command,"acd")
        work=w.Workspace(ui.Model());work.handle("RIGHT")
        self.assertEqual(work.tab,0)
        self.assertEqual(work.model.selected,1)

if __name__=="__main__":unittest.main()
