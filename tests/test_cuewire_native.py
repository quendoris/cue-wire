"""Production C DSP, transport and default launch without scientific Python."""
from array import array
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import cuewire_prepared as prepared
import cuewire_acoustic_session as acoustic
import cuewire_session as session


class NativeTests(unittest.TestCase):
    def test_native_prepare_and_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "prepared"
            binary, bridge, manifest = (work / name for name in ("cuewire", "bridge", "manifest"))
            def build(root, path, flags, env):
                for executable in (binary, path):
                    executable.write_bytes(b"test")
                    executable.chmod(0o700)
            args = argparse.Namespace(acoustic_python=None, wheelhouse=None,
                                      force_private_python=False, library_dir="/wav",
                                      mic=None, monitor=None, latency_ms=25,
                                      mono=False, no_motion=False)
            boot = prepared.bootstrap
            with patch.multiple(prepared, WORK=work, BIN=binary, BRIDGE=bridge, MANIFEST=manifest), \
                 patch.object(prepared, "revision", return_value="revision"), \
                 patch.object(prepared.shutil, "which", return_value="/executable"), \
                 patch.object(boot, "choose_python", side_effect=AssertionError), \
                 patch.object(boot, "checked", return_value=MagicMock(stdout="")) as commands, \
                 patch.object(boot, "build_bridge", side_effect=build), \
                 patch.object(prepared.session, "main", return_value=130) as launch, patch.dict(os.environ):
                prepared._prepare_locked(args)
                self.assertEqual([call.args[0][0] for call in commands.call_args_list],
                                 ["pkg-config", "cargo"])
                data = json.loads(manifest.read_text())
                self.assertEqual(data["dsp"], "native")
                self.assertNotIn("python", data)
                commands.reset_mock()
                self.assertEqual(prepared.run(args), 130)
                commands.assert_not_called()
                argv = launch.call_args.args[0]
                self.assertIn("--native-dsp", argv)
                self.assertNotIn("--acoustic-python", argv)
                bridge.write_bytes(b"modified")
                with self.assertRaisesRegex(RuntimeError, "missing or changed"):
                    prepared.run(args)
                launch.assert_called_once()

    def test_direct_supervision(self):
        mic = "alsa_input.test"
        rows = [{"type": "PipeWire:Interface:Node", "info": {"props": {
            "node.name": mic, "media.class": "Audio/Source", "object.serial": 123}}}]
        with patch.object(session, "scope_active", return_value=True), \
             patch.object(session, "scope_marked", return_value=True), \
             patch.object(acoustic.socket, "socket") as lock, \
             patch.object(acoustic, "graph", return_value=rows), \
             patch.object(acoustic, "own_nodes", return_value=True) as verify, \
             patch.object(acoustic, "native_children", side_effect=AssertionError), \
             patch.object(acoustic.subprocess, "Popen") as start:
            child = start.return_value
            child.pid = 321
            child.poll.return_value = None
            with acoustic.launch(mic, None, sys.executable):
                self.assertEqual(start.call_args.args[0], [
                    str(Path(sys.executable).resolve()), "123", "0", str(os.getpid()), "--native"])
                verify.assert_called_once_with(rows, mic, {321})
            child.terminate.assert_called_once()
            child.wait.assert_called_once()
            lock.return_value.close.assert_called_once()

    def test_capture_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "clock"
            subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                            "tests/voice_capture_clock.c", "-o", exe], cwd=ROOT, check=True)
            subprocess.run([exe], timeout=10, check=True)

    def test_replay_and_native_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test"
            cc = ["cc", "-std=gnu11", "-O3", "-Wall", "-Wextra", "-Werror",
                  "-ffp-contract=off", "-pthread", "-DBRIDGE_RESERVE=0",
                  "tools/cuewire_dsp.c", "-o", exe]
            subprocess.run(cc + ["tests/voice_native_replay.c", "-lm"], cwd=ROOT, check=True)
            x = array("h", [0]) * 96000
            for j in range(5000, len(x)-48, 3333):
                for i in range(48):
                    x[j+i] = (i*13765 % 21837) - 10919
            x[5050:5052] = array("h", [-32768, 32767])
            def play(n):
                p = subprocess.run([exe, str(n)], check=True, input=x.tobytes(),
                                   capture_output=True, timeout=10)
                return array("h", p.stdout), tuple(map(int, p.stderr.split()))
            out, stats = play(512)
            self.assertEqual((out, stats), play(137))
            self.assertEqual(len(out), (len(x)-1440)//256*256)
            self.assertEqual(x[:4800], out[:4800])
            self.assertEqual(x[5050:5052], out[5050:5052])
            self.assertGreater(stats[0], 20)
            self.assertGreater(stats[3], 0)
            self.assertLessEqual(stats[3], stats[2])
            self.assertEqual(stats[3], sum(a != b for a, b in zip(x, out)))
            subprocess.run(cc + ["tests/voice_native_worker.c", "tools/cuewire_dsp_worker.c",
                                  "-lm"], cwd=ROOT, check=True)
            subprocess.run([exe], timeout=20, check=True)
