import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_keymap as k
import cuewire_dynamic_hotkeys as h
import cuewire_workspace as w
import cuewire_console as protocol

class LibraryGestureTests(unittest.TestCase):
    def test_double_canonical_and_conflicts(self):
        self.assertEqual(k.parse_key("ctrl+kp_4 x2"),"CTRL + KP_4 x2")
        self.assertEqual(k.parse_key("KP_4 X2"),"KP_4 x2")
        self.assertEqual(k.validate({"cue:4":"KP_4 x2"}),{"cue:4":"KP_4 x2"})
        for mapping in ({"cue:4":"KP_4 x2","cue:5":"KP_4"},
                        {"cue:4":"KP_4 x2","cue:5":"CTRL+KP_4"},
                        {"stop":"KP_Decimal x2"},
                        {"cue:4":"SUPER+C x2"}):
            with self.assertRaises(k.KeymapError):k.validate(mapping)
        with self.assertRaises(k.KeymapError):k.render_lua({"cue:4":"KP_4 x2"})

    def test_dynamic_aliases_and_dispatch(self):
        mapping={"cue:4":"KP_4 x2","stop":"KP_Decimal"}
        regs=h.registrations(mapping)
        self.assertIn(("cue:4","KP_4","cue:4"),regs)
        self.assertIn(("cue:4","KP_Left","cue:4 alias"),regs)
        token="1"*32;ident="2"*32
        lua=h.render_install(mapping,token,ident)
        self.assertEqual(lua.count("double:4"),2)
        self.assertNotIn("KP_4 x2",lua)
        with patch.object(h,"invocation",return_value=ident),patch.object(
                h.protocol,"request",return_value="OK awaiting double tap") as request:
            self.assertEqual(h.dispatch(ident,"double:4"),0)
            request.assert_called_once_with("tap 4",timeout_seconds=.5)
        self.assertEqual(protocol.operator_command("tap 4"),("remote","tap 4"))

    def test_folder_roundtrip_and_free_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);music=root/"my music";music.mkdir()
            for name in ("B.wav","a.WAV","ignore.mp3"):
                (music/name).touch()
            (music/"link.wav").symlink_to(music/"B.wav")
            folder=root/"private";folder.mkdir(mode=0o700)
            profile=folder/"folder.json"
            with patch.object(k,"DIRECTORY",folder),patch.object(w,"FOLDER_PROFILE",profile):
                self.assertEqual(w.read_folder(),"")
                w.save_folder(str(music))
                self.assertEqual(profile.stat().st_mode&0o777,0o600)
                self.assertEqual(w.read_folder(),str(music))
                files=w.scan_wavs(str(music))
                self.assertEqual([p.name for p in files],["a.WAV","B.wav"])
                self.assertEqual(w.free_slots(files,{0:files[0]}),{1:files[1]})
                self.assertEqual(w.free_slots(files,{i:files[0] for i in range(512)}),{})
                profile.chmod(0o644)
                with self.assertRaises(ValueError):w.read_folder()

if __name__=="__main__":unittest.main()
