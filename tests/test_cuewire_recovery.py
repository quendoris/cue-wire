"""Restart after compositor termination. All Unix endpoints are private fixtures."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_dynamic_hotkeys as hotkeys
import cuewire_prepared as prepared
import cuewire_session as session


class RestartTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"cuewire-v0.1.sock"
        self.enterContext(patch.dict(os.environ,{"XDG_RUNTIME_DIR":temp.name}))
        self.enterContext(patch.object(session,"scope_active",return_value=False))
        self.inactive=self.enterContext(patch.object(hotkeys,"require_inactive"))

    def bind(self):
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.addCleanup(sock.close)
        sock.bind(str(self.path))
        self.path.chmod(0o600)
        return sock

    def test_orphan_before_prepare_and_managed_launch(self):
        self.bind().close()
        with patch.object(prepared,"_prepare_locked") as build:
            prepared.prepare(None)
            build.assert_called_once()
        self.assertFalse(self.path.exists())
        self.bind().close()
        with patch.object(hotkeys,"require_lua",side_effect=RuntimeError("passed endpoint preflight")):
            with self.assertRaisesRegex(RuntimeError,"passed endpoint preflight"):
                session.run_with_hotkeys([])
        self.assertFalse(self.path.exists())

    def test_sigkill_and_immediate_restart(self):
        # A killed listener leaves a real AF_UNIX pathname behind. Keep
        # systemd and Hyprland out of this isolated process-level test.
        program="""
import os, signal, socket, sys
s=socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
os.chmod(sys.argv[1],0o600)
s.listen(1)
print("ready",flush=True)
signal.pause()
"""
        with subprocess.Popen([sys.executable,"-c",program,str(self.path)],
                              stdout=subprocess.PIPE) as child:
            try:
                self.assertEqual(child.stdout.readline(),b"ready\n")
            finally:
                child.kill()
                child.wait(timeout=3)
        self.assertTrue(self.path.is_socket())
        with patch.object(hotkeys,"require_lua",side_effect=RuntimeError("passed endpoint preflight")):
            with self.assertRaisesRegex(RuntimeError,"passed endpoint preflight"):
                session.run_with_hotkeys([])
        self.bind().listen(1)

    def test_live_and_bound_endpoints_untouched(self):
        sock=self.bind()
        with self.assertRaisesRegex(hotkeys.HotkeyError,"still bound"):
            prepared.prepare(None)
        self.assertTrue(self.path.exists())
        sock.listen(1)
        with self.assertRaisesRegex(hotkeys.HotkeyError,"listening"):
            prepared.prepare(None)
        self.assertTrue(self.path.exists())

    def test_unverified_scope_and_busy_lock(self):
        self.path.write_text("keep")
        with hotkeys.runtime_lock(self.root):
            with self.assertRaisesRegex(hotkeys.HotkeyError,"already running"):
                prepared.prepare(None)
        self.inactive.assert_not_called()
        self.inactive.side_effect=hotkeys.HotkeyError("unknown scope")
        with self.assertRaisesRegex(hotkeys.HotkeyError,"unknown scope"):
            prepared.prepare(None)
        self.assertEqual(self.path.read_text(),"keep")

    def test_no_file_or_symlink_cleanup(self):
        real=self.root/"other"
        real.write_text("keep")
        self.path.symlink_to(real)
        with self.assertRaises(hotkeys.HotkeyError):prepared.prepare(None)
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(real.read_text(),"keep")

    def test_automatic_lua_recovery_is_token_scoped(self):
        token="a"*32
        other={"description":"unrelated"}
        rows=[other,{"description":hotkeys.description(token,"panic")}]
        with patch.object(hotkeys,"bindings",return_value=[other]),patch.object(hotkeys,"release") as release:
            self.assertEqual(hotkeys.recover_handles(rows,pending=[token]),[other])
            release.assert_called_once_with(token)
        with patch.object(hotkeys,"lua_eval") as lua:
            with self.assertRaises(hotkeys.HotkeyError):
                hotkeys.recover_handles([{"description":hotkeys.PREFIX+"unknown"}])
            lua.assert_not_called()


if __name__=="__main__":unittest.main()
