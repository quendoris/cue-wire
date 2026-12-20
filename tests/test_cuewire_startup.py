"""First interactive frame, cache-only startup and deferred saved bindings."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cuewire_bind_editor as editor
import cuewire_console as protocol
import cuewire_crash as crash
import cuewire_session as session
import cuewire_tui as ui
import cuewire_tui_live as live
import cuewire_workspace as workspace


class Startup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(workspace, "read_folder", return_value=""))
        self.enterContext(patch.object(editor, "PROFILE", self.root/"groups"))
        self.enterContext(patch.object(editor, "keypad_present", return_value=True))
        self.enterContext(patch.dict(os.environ, {"CUEWIRE_NO_LOUDNESS_CACHE": "1"}))

    def test_signal_path_requires_a_connected_acoustic_input(self):
        m = ui.LiveModel(managed=True)
        m.dsp_backend = "native C"
        for connected, mic, label in [
                (False, "cuewire-m91-e-source", "unknown"),
                (True, "alsa_input.test", "off"),
                (True, "cuewire-m91-e-source", "native C")]:
            m.report = live.LiveReport(connected, "fixture", mic=mic)
            self.assertEqual(ui.panel_lines(m, "Runtime")[-1], "DSP       "+label)
        m.dsp_backend = "Python"
        self.assertIn("Python", ui.panel_lines(m, "Runtime")[-1])

    def test_engine_start_queues_only_missing_original_ids(self):
        with patch.object(session, "scope_active", return_value=True), \
             patch.object(session, "scope_marked", return_value=True), \
             patch.object(session, "socket_path", return_value=self.root/"sock"), \
             patch.object(session, "wait_live"), patch.object(session, "stop_engine"), \
             patch.object(session.subprocess, "Popen") as start, \
             patch.object(protocol, "request", return_value="OK prepared-ids 12"), \
             patch.object(ui, "run_demo", return_value=0) as screen:
            start.return_value.poll.return_value = None
            self.assertEqual(session.run_inside("mic", "sink", ["3=/a.mp3", "12=/b.wav"],
                                                25, False, False, True, True, True), 0)
            self.assertEqual(start.call_args.kwargs["env"]["CUEWIRE_DEFER_ANALYSIS"], "1")
            self.assertEqual(screen.call_args.kwargs["deferred"], {Path("/a.mp3"): 3})
            self.assertEqual(screen.call_args.kwargs["cues"], ("12=/b.wav",))

    def restore(self):
        work = workspace.Workspace(ui.LiveModel(managed=True), ("7=/ready.wav",))
        self.addCleanup(work.close_library)
        groups = [{"gesture": ["KP_4"], "tracks": ["/a.mp3", "/b.wav"]}]
        editor.PROFILE.touch()
        activate = self.enterContext(patch.object(work, "activate_groups"))
        with patch.object(editor, "load", return_value=(groups, "KP_Decimal", False)):
            work.restore_state(auto_import=True, deferred={
                Path("/last.ogg"): 0, Path("/a.mp3"): 19, Path("/b.wav"): 4})
        activate.assert_called_once_with([], "KP_Decimal")
        self.assertEqual(list(work.auto_queue), list(map(Path, ("/a.mp3", "/b.wav", "/last.ogg"))))
        return work, groups, activate

    def test_saved_group_priority_and_no_partial_activation(self):
        work, groups, activate = self.restore()
        with patch.object(protocol, "request", side_effect=[
                "OK preparing 19", "OK prepared 19", "OK preparing 4", "OK prepared 4",
                "OK preparing 0", "ERROR prepare 0: unsupported"]) as request:
            for i in range(3):
                work.tick(i)
                self.assertEqual(activate.call_count, 1)
            work.tick(3)
            self.assertEqual(activate.call_count, 2)
            activate.assert_called_with(groups, "KP_Decimal")
            self.assertEqual(work.binding_editor.active_groups, groups)
            work.tick(4)
            work.tick(5)
            self.assertTrue(request.call_args_list[0].args[0].startswith("prepare-track 19 "))
            self.assertEqual(work.running_cues, {
                19: Path("/a.mp3"), 4: Path("/b.wav"), 7: Path("/ready.wav")})
            self.assertFalse(work.deferred)
            self.assertFalse(work.model.terminated)

    def test_do_not_restore_over_an_edit(self):
        work, _, activate = self.restore()
        work.binding_editor.groups[0]["gesture"] = ["KP_5"]
        with patch.object(protocol, "request", side_effect=[
                "OK preparing 19", "OK prepared 19", "OK preparing 4", "OK prepared 4"]):
            for i in range(4):
                work.tick(i)
        self.assertEqual(activate.call_count, 1)
        self.assertEqual(work.binding_editor.groups[0]["gesture"], ["KP_5"])

    def test_first_frame_precedes_import_and_survives_clean_exit(self):
        start = time.monotonic_ns()
        journal = crash.begin(self.root, "b"*32)
        self.enterContext(patch.object(crash, "ACTIVE", journal))
        crash.event("acoustic-start", native=True)
        crash.event("engine-ready", cache_hits=0, cache_misses=1)
        crash.event("library-deferred", count=1)
        report = self.root/".audit/last-startup.json"
        order = []
        class Output(io.StringIO):
            def flush(self):
                if self.getvalue():
                    order.append("flush")
        def prepare(command, **kwargs):
            self.assertTrue(report.exists())
            order.append("request")
            return "OK preparing 9"
        real_read = os.read
        stdin = MagicMock()
        stdin.fileno.return_value = 77
        with patch.dict(os.environ, {"CUEWIRE_START_NS": str(start)}), \
             patch.object(live, "read_live", return_value=live.LiveReport(True, "stub")), \
             patch.object(ui, "TerminalSession"), patch.object(sys, "stdout", Output()), \
             patch.object(sys, "stdin", stdin), \
             patch.object(ui.select, "select", side_effect=[([], [], []), ([77], [], [])]), \
             patch.object(ui.os, "read") as read, \
             patch.object(protocol, "request", side_effect=prepare):
            read.side_effect = lambda fd, n: b"\x03" if fd==77 else real_read(fd, n)
            self.assertEqual(ui.run_demo(live=True, managed=True, workspace=True,
                                         restore_state=True, auto_import=True,
                                         deferred={Path("/private.ogg"): 9}), 0)
        self.assertEqual(order[:2], ["flush", "request"])
        self.assertEqual(crash.finish(journal, 0, True), ("normal", None))
        self.assertEqual(report.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("private", report.read_text())
        result = json.loads(report.read_text())
        self.assertEqual(result["elapsed_ms"], result["offsets_ms"]["first-frame"])
        self.assertGreaterEqual(result["elapsed_ms"], result["offsets_ms"]["workspace-ready"])
        self.assertEqual(result["deferred"], 1)
        self.assertEqual(result["native_dsp"], 1)
