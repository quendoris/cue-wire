"""Crash evidence contract, no PipeWire, Hyprland or audio data."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cuewire_crash as c
import cuewire_dynamic_hotkeys as h
import cuewire_tui as ui

TOKEN = "a"*32
IDENT = "b"*32
PLAYBACK = (b"[cuewire/playback-v1] cue_underruns=0 music_peak_frames=48000 "
            b"pump_gap_us=5150 capture_gap_us=5300 send_gap_us=5411 local_gap_us=8110 "
            b"send_backlog_frames=0 local_backlog_frames=240\n")


class CrashJournal(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = c.begin(self.root, TOKEN)
        c.ACTIVE = self.path
        self.addCleanup(setattr, c, "ACTIVE", None)

    def verify(self, path):
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        for line in (path/"SHA256SUMS").read_text().splitlines():
            expected, name = line.split("  ", 1)
            p = path/name
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), expected)
        return json.loads((path/"manifest.json").read_text())

    def test_zero_without_operator_request_is_crash(self):
        result, saved = c.finish(self.path, 0, True)
        self.assertEqual(result, "crash")
        self.assertEqual(self.verify(saved)["reason"], "unexpected-exit")

    def test_normal_explicit_stops_are_discarded(self):
        for i, (reason, rc) in enumerate((("exit",0),("quit",0),("ctrl-c",0),
                ("ctrl-d",0),("panic",137),("sigint",130))):
            p = c.begin(self.root, f"{i:032x}")
            c.stop_at(p, reason)
            self.assertEqual(c.finish(p,rc,True), ("normal",None))
            self.assertFalse(p.exists())

    def test_clean_playback_report_is_bounded_private_and_numeric(self):
        fd = c.open_log("engine.log")
        with os.fdopen(fd, "wb") as f:
            f.write(b"private name " * 4096 + b"\n" + PLAYBACK + b"shutdown\n")
        fd = c.open_log("acoustic.log")
        with os.fdopen(fd, "wb") as f:
            f.write(b'graph ready\n{"schema":"cuewire-M9.1f-deadline-bridge-v1",'
                    b'"native_dsp":true,"clock_warnings":7,"dry_bypass_frames":false,'
                    b'"publication_age_max_ns":68000000,"unknown":"private device"}\n')
        c.stop("quit")
        self.assertEqual(c.finish(self.path,0,True), ("normal",None))
        self.assertFalse(self.path.exists())
        target = self.root/".audit"/"last-playback.json"
        self.assertEqual(target.stat().st_mode & 0o777,0o600)
        self.assertEqual(json.loads(target.read_text()), {
            "schema":1,"cue_underruns":0,"music_peak_frames":48000,
            "pump_gap_us":5150,"capture_gap_us":5300,"send_gap_us":5411,
            "local_gap_us":8110,"send_backlog_frames":0,"local_backlog_frames":240,
            "bridge":{"clock_warnings":7,"publication_age_max_ns":68000000}})

    def test_invalid_or_missing_playback_report_keeps_previous_and_allows_cleanup(self):
        target = self.root/".audit"/"last-playback.json"
        target.write_text("previous")
        for i, data in enumerate((b"",PLAYBACK+PLAYBACK,PLAYBACK.replace(b"5150",b"-1"),
                                  PLAYBACK.replace(b"5150",b"18446744073709551616"),
                                  PLAYBACK.rstrip()+b" path=test\n")):
            p = c.begin(self.root,f"{i:032x}")
            fd = c.open_file(p/"engine.log",os.O_WRONLY|os.O_CREAT)
            with os.fdopen(fd,"wb") as f:
                f.write(data)
            c.stop_at(p,"exit")
            self.assertEqual(c.finish(p,0,True), ("normal",None))
            self.assertEqual(target.read_text(),"previous")

    def test_playback_diagnostics_cannot_follow_symlinks_or_interfere_with_stop(self):
        victim = self.root/"untouched"
        victim.write_text("original")
        target = self.root/".audit"/"last-playback.json"
        target.symlink_to(victim)
        (self.path/"acoustic.log").symlink_to(victim)
        with os.fdopen(c.open_log("engine.log"),"wb") as f:
            f.write(PLAYBACK)
        c.stop("ctrl-c")
        self.assertEqual(c.finish(self.path,0,True), ("normal",None))
        self.assertFalse(target.is_symlink())
        self.assertNotIn("bridge",json.loads(target.read_text()))
        self.assertEqual(victim.read_text(),"original")

    def test_observed_failure_overrides_stop_marker(self):
        c.failure("engine-failed", returncode=9)
        c.stop("panic")
        result,saved = c.finish(self.path,137,True)
        self.assertEqual(result,"crash")
        self.assertEqual(self.verify(saved)["reason"],"observed-runtime-failure")

    def test_panic_during_graceful_exit_is_still_intentional(self):
        c.stop("exit")
        c.panic_marker(self.root,TOKEN,IDENT)
        c.collect_panic(self.root,self.path,TOKEN)
        self.assertEqual(c.finish(self.path,-9,True),("normal",None))

    def test_incorrect_exit_after_stop_is_crash(self):
        c.stop("exit")
        self.assertEqual(c.classification(self.path,1,True),
                         ("crash","exit-after-stop-request"))

    def test_child_sigkill_preserves_diagnostics_written_before_death(self):
        fd = c.open_log("engine.log")
        try:
            child = subprocess.Popen([sys.executable,"-c",
                "import os,signal; print('before kill',flush=True); os.kill(os.getpid(), signal.SIGKILL)"],
                stdout=fd, stderr=fd)
            self.assertEqual(child.wait(timeout=5),-signal.SIGKILL)
        finally:
            os.close(fd)
        result,saved = c.finish(self.path,-9,True)
        self.assertEqual(result,"crash")
        self.verify(saved)
        self.assertIn("before kill",(saved/"engine.log").read_text())

    def test_pending_recovery_and_cleanup_uncertainty(self):
        c.event("engine-ready")
        self.assertEqual(c.finish(self.path,0,False),("crash",self.path))
        self.assertFalse((self.path/"SHA256SUMS").exists())
        saved, = c.recover(self.root)
        self.assertEqual(self.verify(saved)["reason"],"guardian-abandoned")

    def test_panic_marker_written_before_emergency_and_stale_refused(self):
        def kill(*args,**kwargs):
            self.assertEqual(c.read_record(self.root/("cuewire-stop-"+TOKEN+".json"))["reason"],"panic")
        with patch.object(h,"runtime_directory",return_value=self.root), patch.object(h,"invocation",return_value=IDENT), \
             patch.object(h,"call",side_effect=kill) as call:
            self.assertEqual(h.dispatch(IDENT,"panic",TOKEN),0)
            call.assert_called_once()
            c.collect_panic(self.root,self.path,TOKEN)
            self.assertEqual(c.classification(self.path,137,True),("normal","panic"))
            with self.assertRaises(h.HotkeyError):
                h.dispatch("c"*32,"panic",TOKEN)

    def test_panic_does_not_depend_on_working_journal(self):
        with patch.object(h,"runtime_directory",return_value=self.root), patch.object(h,"invocation",return_value=IDENT), \
             patch.object(c,"panic_marker",side_effect=OSError("disk full")), \
             patch.object(h,"call") as emergency:
            self.assertEqual(h.dispatch(IDENT,"panic",TOKEN),0)
            emergency.assert_called_once()

    def test_symlink_not_followed(self):
        victim=self.root/"victim"
        victim.write_text("untouched")
        (self.path/"engine.log").symlink_to(victim)
        with self.assertRaises(OSError):
            c.open_log("engine.log")
        self.assertEqual(victim.read_text(),"untouched")

    def test_explicit_tui_exit_cannot_overwrite_connection_failure(self):
        model=ui.LiveModel(managed=True)
        model.fail_exit("control lost")
        ui.apply_key(model,"CTRL_C")
        self.assertIsNone(model.termination_reason)
        self.assertEqual(model.termination_failure,"control lost")
        model=ui.LiveModel(managed=True)
        ui.apply_key(model,"CTRL_D")
        self.assertEqual(model.termination_reason,"ctrl-d")


if __name__ == "__main__":
    unittest.main()
