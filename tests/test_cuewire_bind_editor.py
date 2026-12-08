import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_bind_editor as e
import cuewire_workspace as w
import cuewire_tui as ui
import cuewire_keymap as k

class EditorTests(unittest.TestCase):
    def test_empty_tab_no_io_and_command(self):
        m=ui.Model();work=w.Workspace(m)
        with patch.object(e.os,"scandir",side_effect=AssertionError("no scan")),patch.object(e,"load",side_effect=AssertionError("no profile read")):
            work.switch(2)
            self.assertEqual(work.binding_editor.files,[])
            self.assertTrue(work.command("binds"))
            self.assertEqual(work.tab,2)
            self.assertIsNone(work.binding_editor.folder)
        self.assertEqual(e.options('binds -d "/music/my files" --free'),("/music/my files",True))
        work.handle("CTRL_C");self.assertTrue(m.terminated)

    def test_select_group_conflicts_and_explicit_save(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/"music";folder.mkdir()
            for n in ("a.wav","b.wav","ignore.mp3"):(folder/n).touch()
            (folder/"link.wav").symlink_to(folder/"a.wav")
            audit=root/"audit";audit.mkdir(mode=0o700)
            with patch.object(k,"DIRECTORY",audit),patch.object(e,"PROFILE",audit/"draft.json"):
                x=e.Editor(str(folder))
                self.assertEqual(len(x.files),2)
                x.select(x.files);x.action("assign");x.keypad("4");x.keypad("7")
                self.assertEqual(x.groups,[])
                self.assertTrue(x.binding)
                x.handle("ENTER")
                self.assertEqual(x.groups[0]["gesture"],["KP_4","KP_7"])
                self.assertEqual(len(x.groups[0]["tracks"]),2)
                self.assertEqual(len(x.items()),1)
                self.assertFalse(e.PROFILE.exists())
                x.action("save")
                self.assertEqual(e.load()[0],x.groups)
                self.assertEqual(e.PROFILE.stat().st_mode&0o777,0o600)
                with self.assertRaises(ValueError):e.Editor().action("save")
                with self.assertRaises(ValueError):e.validate(x.groups,"KP_4",False)
                with self.assertRaises(ValueError):e.sequence("F8,F9",False)
                self.assertEqual(e.sequence("F8,CTRL+F9",True),("F8","CTRL + F9"))

    def test_mouse_fragmentation_and_interrupt(self):
        reader=ui.KeyReader()
        self.assertEqual(reader.feed(b"\x1b[<0;12;"),[])
        self.assertEqual(reader.feed(b"7M"),["MOUSE:0:11:6"])
        self.assertEqual(reader.feed(b"\x1b[<0;12;7m"),[])
        self.assertEqual(reader.feed(b"\x1b[<64;1;1M"),["MOUSE:64:0:0"])
        self.assertEqual(reader.feed(b"\x1b[<0;12;\x03"),["CTRL_C"])

    def test_tab_paint_preserves_dock_and_click_targets(self):
        model=ui.Model(motion=False);work=w.Workspace(model)
        work.switch(2)
        canvas,geo=w.paint(work,130,42)
        original,_=ui.paint(model,130,42)
        self.assertEqual(canvas.cells[geo.dock.y:],original.cells[geo.dock.y:])
        self.assertIn("BINDINGS / MUSIC OBJECTS",canvas.plain())
        self.assertTrue(work.binding_editor.targets)
        for rect,kind,value in work.binding_editor.targets:
            self.assertGreaterEqual(rect.y,4)
            self.assertLessEqual(rect.y+rect.h,geo.dock.y)
        rect,_,_=next(t for t in work.binding_editor.targets if t[1:]==("action","directory"))
        work.handle(f"MOUSE:0:{rect.x}:{rect.y}")
        self.assertEqual(work.binding_editor.field,"directory")
        work.handle("CTRL_C");self.assertTrue(model.terminated)

if __name__=="__main__":unittest.main()
