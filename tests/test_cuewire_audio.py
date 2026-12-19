"""Real Linux notifications, with a stub only for the engine socket."""
from pathlib import Path
import os
import select
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import cuewire_audio as audio
import cuewire_bind_editor as editor
import cuewire_console as protocol
import cuewire_session as session
import cuewire_tui as ui
import cuewire_workspace as workspace


class LiveLibrary(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.music=self.root/"music"
        self.music.mkdir()
        self.work=workspace.Workspace(ui.LiveModel(managed=True))
        self.addCleanup(self.work.close_library)
        with patch.object(workspace,"read_folder",return_value=str(self.music)), \
             patch.object(editor,"PROFILE",self.root/"groups.json"):
            self.work.restore_state(auto_import=True)
        self.ed=self.work.binding_editor

    def ready(self):
        return bool(select.select([self.work.watch.fd],[],[],.1)[0])

    def events(self):
        self.assertTrue(self.ready())
        with patch("os.scandir",side_effect=AssertionError("unexpected full scan")):
            self.work.read_library_events()

    def test_normal_copy_not_seen_until_closed_then_replacement_keeps_id(self):
        p=self.music/"Музыка.Mp3"
        self.assertFalse(os.get_inheritable(self.work.watch.fd))
        with p.open("wb") as out:
            out.write(b"partial")
            out.flush()
            self.assertFalse(self.ready())
        self.events()
        self.assertIn(p,self.ed.files)
        self.assertFalse(self.work.running_cues)
        with patch.object(protocol,"request",side_effect=["OK preparing 0","OK prepared 0"]*2) as req:
            self.work.tick(1)
            self.assertFalse(self.work.running_cues)
            self.work.tick(2)
            self.assertEqual(self.work.running_cues,{0:p})
            new=self.root/"part"
            new.write_bytes(b"replacement")
            new.replace(p)
            self.events()
            self.work.tick(3)
            self.work.tick(4)
            self.assertEqual(req.call_args_list[0].args,req.call_args_list[2].args)
            self.assertEqual(self.work.running_cues,{0:p})
            self.assertEqual(self.ed.meta[p][0],11)
        p.unlink()
        self.events()
        self.assertNotIn(p,self.ed.files)
        self.assertFalse(self.work.auto_queue)
        self.assertFalse(self.ready())

    def test_atomic_move_burst_bad_then_good_no_implicit_assignment(self):
        bad=self.music/"a.ogg"
        good=self.music/"b.OPUS"
        bad.write_bytes(b"bad")
        bad.write_bytes(b"bad again")
        (self.music/"part.tmp").touch()
        (self.music/"part.tmp").rename(good)
        (self.music/"alias.mp3").symlink_to(bad)
        (self.music/"ignore.m3u").touch()
        (self.music/".temp.flac").touch()
        self.events()
        self.assertEqual(self.work.files,(bad,good))
        with patch.object(protocol,"request",side_effect=[
                "OK preparing 0","ERROR prepare 0: unsupported","OK preparing 0","OK prepared 0"]) as req:
            for n in range(10):self.work.tick(n)
            self.assertEqual(req.call_count,4)
        self.assertEqual(self.work.running_cues,{0:good})
        self.assertFalse(self.ed.groups)
        self.assertFalse(self.work.model.terminated)

    def test_transient_socket_stall_does_not_close_mic_or_repeat_import(self):
        path=self.music/"delayed.mp3"
        path.touch()
        self.events()
        with patch.object(protocol,"request",side_effect=[
                protocol.ConsoleError("timeout"),protocol.ConsoleError("timeout"),
                "OK preparing 0","OK prepared 0"]) as req:
            for n in range(5):self.work.tick(n)
            self.assertEqual([x.args[0].split()[0] for x in req.call_args_list],
                             ["prepare-track","prepare-poll","prepare-poll","prepare-poll"])
        self.assertFalse(self.work.model.terminated)
        self.assertEqual(self.work.running_cues,{0:path})

    def test_search_selection_cursor_and_edit_preserved(self):
        p=self.music/"two.flac"
        p.touch()
        self.events()
        self.ed.selected={p}
        self.ed.field="search"
        self.ed.text="o"
        self.ed.pending=["KP_7"]
        (self.music/"one.ogg").touch()
        self.events()
        self.assertEqual(self.ed.selected,{p})
        self.assertEqual(self.ed.items()[self.ed.cursor][0],(p,))
        self.assertEqual((self.ed.field,self.ed.text,self.ed.pending),("search","o",["KP_7"]))

    def test_kernel_overflow_once_and_no_background_walk(self):
        (self.music/"later.flac").touch()
        with patch.object(self.work.watch,"read",return_value=None), \
             patch.object(workspace,"scan_wavs",wraps=workspace.scan_wavs) as scan:
            self.work.read_library_events()
            self.assertEqual(scan.call_count,1)
        self.assertEqual(len(self.work.auto_queue),1)
        self.work.auto_queue.clear()
        with patch("os.scandir",side_effect=AssertionError("idle scan")), \
             patch.object(self.work.watch,"read",side_effect=AssertionError("idle read")), \
             patch.object(protocol,"request",side_effect=AssertionError("idle IPC")):
            for n in range(500):self.work.tick(n)

    def test_directory_switch_and_lost_watch(self):
        old=self.work.watch
        new=self.root/"other"
        new.mkdir()
        with patch.object(workspace,"save_folder"):
            self.ed.open(str(new))
        self.assertEqual(old.fd,-1)
        (self.music/"old.ogg").touch()
        self.assertFalse(self.ready())
        (new/"new.ogg").touch()
        self.events()
        self.assertEqual(self.ed.files,[new/"new.ogg"])
        new.rename(self.root/"moved")
        self.events()
        self.assertIsNone(self.work.watch)
        self.assertFalse(self.work.model.terminated)

    def test_extensions_snapshot_and_confirmed_ids(self):
        for suffix in ("flac","MP3","m4a","OPUS","webm","aiff","ac3","wma","wv","mpc","caf","dts","aac"):
            p=self.music/("cue."+suffix)
            p.write_bytes(b"fixture")
            self.assertTrue(audio.supported(p))
            self.assertEqual(session.parse_cues(["0="+str(p)]),["0="+str(p)])
        for name in ("ignore.txt","file.mp3.part","link.url","list.m3u","mix.ffconcat"):
            (self.music/name).touch()
            self.assertFalse(audio.supported(name))
        self.assertEqual(len(session.directory_cues(str(self.music))),13)
        self.assertEqual(len(editor.Editor(str(self.music)).files),13)
        cues=[f"{n}=/tmp/{n}.mp3" for n in range(512)]
        response="OK prepared-ids "+",".join(str(n) for n in range(512))
        self.assertLess(len(response)+1,protocol.MAX_RESPONSE)
        self.assertEqual(session.confirmed_cues(cues,response),cues)
        self.assertEqual(session.confirmed_cues(cues,"OK prepared-ids -"),[])
        self.assertEqual(session.confirmed_cues(cues,"OK prepared-ids 0,511"),[cues[0],cues[511]])
        for ids in ("512","1,1","3,2a","-1"):
            with self.assertRaises(session.SessionError):
                session.confirmed_cues(cues,"OK prepared-ids "+ids)

    def test_watch_spans_initial_snapshot_and_startup(self):
        w=audio.DirectoryWatch(self.music)
        self.addCleanup(w.close)
        self.assertEqual(session.directory_cues(str(self.music)),[])
        p=self.music/"during-startup.ogg"
        p.touch()
        with patch.object(workspace,"read_folder",return_value=str(self.music)), \
             patch.object(editor,"PROFILE",self.root/"groups.json"):
            self.work.restore_state(auto_import=True,watch=w)
        self.events()
        self.assertEqual(list(self.work.auto_queue),[p])


class Launcher(unittest.TestCase):
    def test_shell_dispatch_builds_only_when_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            stub=Path(d)/"python3"
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            stub.chmod(0o700)
            for args,target in [([],["tools/cuewire_prepared.py","run"]),
                                (["--prepare"],["tools/cuewire_prepared.py","prepare"]),
                                (["--bootstrap"],["tools/cuewire_session.py","--run"])]:
                result=subprocess.check_output([ROOT/"run",*args,"--library-dir","/a b"],
                    cwd=d,env={**os.environ,"PATH":d+":"+os.environ["PATH"]},text=True).splitlines()
                self.assertEqual(result[:2],target)
                self.assertEqual(result[-2:],["--library-dir","/a b"])
                self.assertEqual("--bootstrap" in result,args==["--bootstrap"])


if __name__=="__main__":unittest.main()
