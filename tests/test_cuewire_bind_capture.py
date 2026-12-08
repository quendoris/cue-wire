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
        with self.assertRaises(ValueError):
            e.validate([{"gesture":["KP_4"],"tracks":["/a.wav"]},{"gesture":["KP_4","KP_7"],"tracks":["/b.wav"]}],"KP_Decimal",False)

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

    def test_arrows_and_command_caret(self):
        reader=ui.KeyReader()
        self.assertEqual(reader.feed(b"\x1bOA\x1bOB\x1bOC\x1bOD"),["UP","DOWN","RIGHT","LEFT"])
        m=ui.Model(focus="command",command="ac")
        ui.apply_key(m,"LEFT");ui.apply_key(m,"b")
        self.assertEqual(m.command,"abc")
        ui.apply_key(m,"BACKSPACE");self.assertEqual(m.command,"ac")
        ui.apply_key(m,"RIGHT");ui.apply_key(m,"d");self.assertEqual(m.command,"acd")
        work=w.Workspace(ui.Model());work.handle("RIGHT")
        self.assertEqual(work.tab,1)

if __name__=="__main__":unittest.main()
