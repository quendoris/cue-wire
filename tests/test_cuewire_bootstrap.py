import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_bootstrap as boot

class BootstrapTests(unittest.TestCase):
    def wheelhouse(self,root):
        data={}
        for name,version in boot.PINS.items():
            p=root/(name+"-"+version+"-cp314-cp314-manylinux_x86_64.whl")
            p.write_bytes(name.encode())
            data[name]={"filename":p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
        (root/"wheels.json").write_text(json.dumps(data))
        return data

    def test_wheel_manifest_hash_and_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); data=self.wheelhouse(root)
            with patch.object(boot,"trusted_wheels",return_value=data):
                lock=boot.wheel_requirements(root)
                self.assertEqual(lock.count("--hash=sha256:"),2)
                (root/data["numpy"]["filename"]).write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError,"hash mismatch"):boot.wheel_requirements(root)

    def test_manifest_rejects_path_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); data=self.wheelhouse(root)
            data["numpy"]["filename"]="../"+data["numpy"]["filename"]
            (root/"wheels.json").write_text(json.dumps(data))
            with self.assertRaises(RuntimeError):boot.wheel_requirements(root)

    def test_guardian_cleans_only_owned_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); seen=[]
            def runner(args):
                path=Path(args[-1]);seen.append(path)
                (path/"file").write_text("temporary")
                return 130
            def command(args):
                return subprocess.CompletedProcess(args,0,b"LoadState=not-found\nActiveState=inactive\n",b"")
            self.assertEqual(boot.guarded(root,[],runner,command,"scope"),130)
            self.assertFalse(seen[0].exists())

    def test_guardian_retains_on_unverified_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);seen=[]
            def runner(args):
                seen.append(Path(args[-1]))
                return 2
            def command(args):
                return subprocess.CompletedProcess(args,1,b"",b"")
            self.assertEqual(boot.guarded(root,[],runner,command,"scope"),2)
            self.assertTrue(seen[0].is_dir())

    def test_missing_python_does_not_install_or_download(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(boot,"probe",return_value=False),patch.object(boot,"checked") as run:
            with self.assertRaisesRegex(RuntimeError,"No automatic download"):
                boot.choose_python(Path(tmp),None,None)
            run.assert_not_called()
