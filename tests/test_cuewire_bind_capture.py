"""Synthetic only; never touch actual input devices or a live engine."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_bind_editor as e
import cuewire_workspace as w
import cuewire_tui as ui
import cuewire_dynamic_hotkeys as h
import cuewire_console as protocol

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
