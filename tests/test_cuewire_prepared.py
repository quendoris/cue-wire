"""Prepared-launch contract: offline artifacts, no implicit build on run."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cuewire_prepared as prepared


class PreparedRuntimeTests(unittest.TestCase):
    def test_run_reuses_artifacts_and_preserves_managed_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / "prepared"
            work.mkdir(mode=0o700)
            binary, bridge, python = (work / name for name in ("bin", "bridge", "python"))
            for p in (binary, bridge, python):
                p.write_bytes(p.name.encode())
                p.chmod(0o700)
            manifest = work / "manifest.json"
            data = {"schema": 1, "commit": "test-head",
                    "engine_sha256": prepared.digest(binary),
                    "bridge_sha256": prepared.digest(bridge),
                    "python": str(python),
                    "python_executable_sha256": prepared.digest(python),
                    "pins": prepared.bootstrap.PINS}
            manifest.write_text(json.dumps(data))
            args = argparse.Namespace(library_dir="/some/wavs", mic=None, monitor=None,
                                      latency_ms=25, mono=False, no_motion=False)
            with patch.multiple(prepared, WORK=work, BIN=binary, BRIDGE=bridge,
                                MANIFEST=manifest), \
                 patch.object(prepared, "revision", return_value="test-head"), \
                 patch.object(prepared.bootstrap, "choose_python") as choose, \
                 patch.object(prepared.bootstrap, "checked") as build, \
                 patch.object(prepared.os, "execv") as launch, \
                 patch.dict(os.environ):
                prepared.run(args)
                choose.assert_not_called()
                build.assert_not_called()
                argv = launch.call_args.args[1]
                for option in ("--run", "--hotkeys", "--workspace", "--pcm",
                               "--normalize", "--acoustic"):
                    self.assertIn(option, argv)
                self.assertNotIn("--bootstrap", argv)
                self.assertIn(str(bridge), argv)
                self.assertIn(str(python), argv)
                launch.reset_mock()
                binary.write_bytes(b"tampered")
                with self.assertRaisesRegex(RuntimeError, "missing or changed"):
                    prepared.run(args)
                launch.assert_not_called()

    def test_diagnostic_tail_does_not_move_writer_offset(self):
        fd = os.memfd_create("cuewire-test")
        try:
            os.write(fd, b"old\nlast\n")
            before = os.lseek(fd, 0, os.SEEK_CUR)
            self.assertEqual(prepared.session.diagnostic_tail(fd, 5), "last")
            self.assertEqual(os.lseek(fd, 0, os.SEEK_CUR), before)
        finally:
            os.close(fd)


if __name__ == "__main__":
    unittest.main()
