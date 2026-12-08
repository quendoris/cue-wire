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
                other=e.Editor();other.action("save")
                self.assertTrue(other.replace_pending)
                self.assertEqual(e.load()[0],x.groups)
                with self.assertRaises(ValueError):e.validate(x.groups,"KP_4",False)
                with self.assertRaises(ValueError):e.sequence("F8,F9",False)
                self.assertEqual(e.sequence("F8,CTRL+F9",True),("F8","CTRL + F9"))

    def test_shared_prefix_and_double_press_survive_profile_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);audit=root/"audit";audit.mkdir(mode=0o700)
            for name in ("a.wav","b.wav","c.wav"):(root/name).touch()
            with patch.object(k,"DIRECTORY",audit),patch.object(e,"PROFILE",audit/"draft.json"):
                ed=e.Editor(str(root))
                for name,gesture in (("a.wav",("1",)),("b.wav",("1","1")),("c.wav",("1","2"))):
                    ed.select((root/name,))
                    for n in gesture:ed.keypad(n)
                    ed.confirm()
                ed.persist()
                self.assertEqual(e.load()[0],ed.groups)
                with self.assertRaises(ValueError):
                    e.validate(ed.groups+[{"gesture":["KP_1","KP_2"],"tracks":["/other.wav"]}],"KP_Decimal",False)

    def test_filters_preserve_groups_and_unicode_search(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"Музыка";root.mkdir()
            for name in ("Волна.wav","Голос.wav","Песня.wav"):(root/name).touch()
            ed=e.Editor(str(root))
            ed.groups=[{"gesture":["KP_1"],"tracks":[str(root/"Волна.wav"),str(root/"Голос.wav")]}]
            ed.active_groups=list(ed.groups)
            self.assertEqual(len(ed.items()),2)
            ed.select((root/"Песня.wav",))
            ed.action("filter")
            self.assertFalse(ed.selected)
            self.assertFalse(ed.binding)
            self.assertEqual(len(ed.items()),1)
            self.assertEqual(len(ed.items()[0][0]),2)
            ed.search="гОЛОС"
            self.assertEqual(len(ed.items()),1)
            ed.search=""
            ed.action("filter")
            self.assertEqual(ed.items(),[((root/"Песня.wav",),None)])
            ed.action("filter")
            canvas=ui.Canvas(100,25,0)
            e.paint(ed,canvas)
            shown=canvas.plain()
            self.assertIn("Музыка",shown)
            self.assertIn("Волна.wav",shown)
            self.assertNotIn("[Apply]",shown)
            self.assertNotIn("[7]",shown)
            self.assertIn("[free]",shown)

    def test_saved_profile_explicit_restore_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            audit=Path(d)/"audit";audit.mkdir(mode=0o700)
            with patch.object(k,"DIRECTORY",audit),patch.object(e,"PROFILE",audit/"draft.json"):
                old=[{"gesture":["KP_1"],"tracks":["/music/Волна.wav"]}]
                e.save(old,"KP_Decimal",False)
                ed=e.Editor()
                with patch.object(ed,"activate") as activate:
                    ed.action("load")
                    activate.assert_called_once_with(old,"KP_Decimal")
                self.assertEqual(ed.active_groups,old)
                self.assertTrue(ed.loaded)
                other=e.Editor()
                other.action("save")
                self.assertTrue(other.replace_pending)
                self.assertEqual(e.load()[0],old)
                other.action("save-replace")
                self.assertEqual(e.load()[0],[])
                self.assertFalse(other.replace_pending)

    def test_clipboard_path_validation(self):
        self.assertEqual(e.clipboard_directory("/data/Моя музыка\n".encode()),"/data/Моя музыка")
        self.assertEqual(e.clipboard_directory(b"/data/space "),"/data/space ")
        for raw in (b"",b"relative",b"file:///data/a",b"/a\n/b",b"/a\x00",b"/\xff",b"/"+b"x"*4096):
            self.assertIsNone(e.clipboard_directory(raw))

    def test_directory_click_pastes_only_on_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=root/"a";a.mkdir();b=root/"Музыка B";b.mkdir()
            ed=e.Editor(str(a))
            e.paint(ed,ui.Canvas(100,25,0))
            rect,_,_=next(t for t in ed.targets if t[1:]==("action","directory"))
            with patch.object(e,"read_clipboard_directory",return_value=str(b)) as read:
                ed.handle(f"MOUSE:0:{rect.x}:{rect.y}")
                read.assert_called_once_with()
                self.assertEqual(ed.folder,a)
                self.assertEqual(ed.text,str(b))
                ed.handle("ESC")
                self.assertEqual(ed.folder,a)
                ed.handle(f"MOUSE:0:{rect.x}:{rect.y}")
                ed.handle("ENTER")
                self.assertEqual(ed.folder,b)
            with patch.object(e,"read_clipboard_directory",side_effect=AssertionError("manual path read clipboard")):
                ed.action("directory")
                self.assertEqual(ed.text,str(b))
                demo=e.Editor(allow_io=False)
                demo.click_directory()
                self.assertEqual(demo.field,"directory")
            with patch.object(e,"read_clipboard_directory",return_value=None):
                ed.click_directory()
                self.assertEqual(ed.text,str(b))

    def test_missing_clipboard_provider_is_optional(self):
        with patch.object(e.subprocess,"Popen",side_effect=FileNotFoundError):
            self.assertIsNone(e.read_clipboard_directory())

    def test_mouse_controls_remain_usable_during_search_and_directory_edit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);sub=root/"Музыка";sub.mkdir()
            for name in ("Альфа.wav","Бета.wav"):(root/name).touch()
            (sub/"Other.wav").touch()
            ed=e.Editor(str(root))
            def click(kind,value):
                e.paint(ed,ui.Canvas(100,25,0))
                rect,_,_=next(t for t in ed.targets if t[1:]==(kind,value))
                ed.handle(f"MOUSE:0:{rect.x}:{rect.y}")
            click("action","search")
            for ch in "бЕТ":ed.handle(ch)
            self.assertEqual([v[0][0].name for v in ed.items()],["Бета.wav"])
            ed.handle("ESC")
            self.assertEqual(len(ed.items()),2)
            click("action","search")
            for ch in "аль":ed.handle(ch)
            click("action","sort")
            self.assertEqual(ed.sort,1)
            self.assertEqual(ed.search,"аль")
            self.assertIsNone(ed.field)
            ed.action("directory");ed.handle("CTRL_U")
            click("dir",sub)
            self.assertEqual(ed.folder,sub)
            self.assertEqual(ed.search,"")
            self.assertIsNone(ed.field)
            self.assertEqual([v[0][0].name for v in ed.items()],["Other.wav"])
            click("dir",root)
            self.assertEqual(ed.folder,root)
            ed.action("directory");ed.handle("CTRL_U")
            for ch in "relative":ed.handle(ch)
            ed.handle("ENTER")
            self.assertEqual(ed.field,"directory")
            self.assertEqual(ed.text,"relative")
            self.assertEqual(ed.folder,root)
            click("action","layout")
            self.assertEqual(ed.layout,1)
            self.assertIsNone(ed.field)

    def test_workspace_mouse_can_leave_command_dock_without_execution(self):
        model=ui.Model(motion=False);work=w.Workspace(model);work.switch(2)
        work.handle("ENTER")
        self.assertEqual(model.focus,"command")
        model.command="play 4"
        w.paint(work,130,42)
        rect,_,_=next(t for t in work.binding_editor.targets if t[1:]==("action","sort"))
        with patch.object(model,"execute",side_effect=AssertionError("command executed")):
            work.handle(f"MOUSE:0:{rect.x}:{rect.y}")
        self.assertEqual(model.focus,"window")
        self.assertEqual(model.command,"")
        self.assertEqual(work.binding_editor.sort,1)
        model.focus="command";model.waiting_quit=True
        work.handle(f"MOUSE:0:{rect.x}:{rect.y}")
        self.assertTrue(model.waiting_quit)
        self.assertEqual(work.binding_editor.sort,1)

    def test_text_field_arrows_edit_in_place_without_changing_tab(self):
        work=w.Workspace(ui.Model());work.switch(2)
        ed=work.binding_editor
        ed.action("search")
        for ch in "ав":work.handle(ch)
        work.handle("LEFT");work.handle("б")
        self.assertEqual(ed.text,"абв")
        self.assertEqual(work.tab,2)
        frame,_=w.paint(work,100,32)
        self.assertEqual([c.char for row in frame.cells for c in row if c.cursor],["в"])
        work.handle("BACKSPACE")
        self.assertEqual(ed.text,"ав")
        work.handle("DELETE")
        self.assertEqual(ed.text,"а")
        work.handle("ENTER")
        self.assertEqual(ed.search,"а")
        self.assertIsNone(ed.field)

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
        original,_=ui.paint(model,130,42,workspace_nav=True)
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
