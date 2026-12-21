"""Disposable local Git remotes and signing identities. No GitHub or agent access."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "tools"))
import build_source_release as builder
import publish_release as pub


class SourceRelease(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        temp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {"HOME": str(temp), "PATH": os.environ["PATH"],
                            "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}, clear=True))
        root = self.root = temp / "repo"
        root.mkdir()
        self.assets = temp / "assets"
        self.key = temp / "test"
        self.signers = root / "release/allowed_signers.txt"
        self.origin = temp / "remote.git"
        stack.enter_context(patch.multiple(pub, ROOT=root, SIGNERS=self.signers,
                            NOTES=root / "release" / f"{pub.TAG}.md"))
        pub.git("init", "-q", "-b", pub.BRANCH)
        pub.git("config", "user.name", "Fixture")
        pub.git("config", "user.email", "fixture@example.invalid")
        pub.git("config", "user.signingkey", str(self.key))
        pub.git("init", "-q", "--bare", str(self.origin))
        pub.git("remote", "add", "origin", str(self.origin))
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.key], check=True)
        for name in builder.ALLOWED_CHANGES | {"run", "LICENSE", "tools/prepare_release_wheels.py",
                "tools/cuewire_dsp.c", "tools/cuewire_dsp_worker.c", "src/pcm_live/transport.rs"}:
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(SOURCE / name, dest)
        self.signers.write_text('quendoris namespaces="git,cuewire-release" ' +
                                self.key.with_suffix(".pub").read_text())
        pub.git("add", ".")
        pub.git("commit", "-qm", "fixture")
        base = pub.git("rev-parse", "HEAD")
        stack.enter_context(patch.object(builder, "BASE", base))
        stack.enter_context(patch.object(pub, "BASE", base))
        (root / "README.md").write_text("fixture\n")
        pub.git("commit", "-qam", "candidate")
        self.candidate = pub.git("rev-parse", "HEAD")
        pub.git("push", "-q", "origin", f"{base}:{pub.MAIN}", f"HEAD:{pub.STAGING}")

    def test_sign_verify_atomic_push_retry_and_tamper_refusal(self):
        before = pub.remote_refs()
        commit, tag = pub.prepare(self.candidate, self.assets)
        self.assertEqual(before, pub.remote_refs())
        self.assertEqual(self.candidate, pub.git("rev-parse", commit + "^"))
        manifest = json.loads((self.assets / "release-manifest.json").read_text())
        self.assertEqual(manifest["commit"], commit)
        self.assertEqual(manifest["archive_sha256"], builder.sha(self.assets / builder.ARCHIVE))
        self.assertEqual(manifest["tree"], pub.git("rev-parse", "HEAD^{tree}"))
        (self.root / "private.wav").write_bytes(b"exclude me")
        self.assertEqual(pub.prepare(self.candidate, self.assets), (commit, tag))
        with patch.object(pub, "api", side_effect=lambda path: {
                "sha": path.split("/")[-1], "verification": {"verified": True}}):
            pub.push_signed(before, self.candidate, commit, tag)
            pub.push_signed(pub.remote_refs(), self.candidate, commit, tag)
        self.assertEqual(pub.remote_refs(), {pub.REF:tag, pub.MAIN:commit, pub.STAGING:commit})
        (self.assets / builder.ARCHIVE).write_bytes(b"tamper")
        with self.assertRaisesRegex(ValueError, "Rebuild differs"):
            pub.prepare(self.candidate, self.assets)

    def test_other_ssh_key_cannot_publish(self):
        other = self.root.parent / "other"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True)
        pub.git("config", "user.signingkey", str(other))
        with self.assertRaises(subprocess.CalledProcessError):
            pub.prepare(self.candidate, self.assets)
        self.assertNotIn(pub.REF, pub.remote_refs())
        self.assertFalse(self.assets.exists())

    def test_reject_runtime_change_and_dirty_tree(self):
        (self.root / "run").write_text("change")
        with self.assertRaisesRegex(ValueError, "not clean"):
            builder.build(self.root, self.assets)
        pub.git("commit", "-qam", "change launcher")
        with self.assertRaisesRegex(ValueError, "Unreviewed"):
            builder.build(self.root, self.assets)

    def test_no_publication_until_all_draft_digests_match(self):
        commit, tag = pub.prepare(self.candidate, self.assets)
        row = {"id": 73, "tag_name": pub.TAG, "name": pub.TITLE, "body": pub.NOTES.read_text(),
               "draft": True, "prerelease": False, "assets": [], "html_url": "local-test"}
        def api(path, *args):
            if path.startswith("releases?"):
                return [row]
            if "PATCH" in args:
                self.assertTrue(row["draft"])
                self.assertEqual(len(row["assets"]), 4)
                row["draft"] = False
            return row
        def upload(*args):
            self.assertEqual(args[:3], ("gh", "release", "upload"))
            for path in args[6:]:
                row["assets"].append({"name":path.name, "state":"uploaded",
                                     "size":path.stat().st_size, "digest":"sha256:"+builder.sha(path)})
            row["assets"][-1]["digest"] = "invalid"
        with patch.object(pub, "api", side_effect=api), patch.object(pub, "run", side_effect=upload), \
             patch.object(pub, "remote_refs", return_value={pub.REF: tag}):
            with self.assertRaisesRegex(ValueError, "asset differs"):
                pub.publish(self.assets, commit, tag)
            self.assertTrue(row["draft"])
            last = row["assets"][-1]
            last["digest"] = "sha256:" + builder.sha(self.assets / last["name"])
            pub.publish(self.assets, commit, tag)
            self.assertFalse(row["draft"])
            pub.publish(self.assets, commit, tag)
