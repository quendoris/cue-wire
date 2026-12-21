#!/usr/bin/env python3
"""Sign and publish the accepted CueWire source tree from the maintainer's checkout."""
import argparse
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

from build_source_release import ARCHIVE, BASE, TAG, build, check_revision, sha

ROOT = Path(__file__).resolve().parents[1]
REPO = "quendoris/cue-wire"
BRANCH = "feature/release-hardening"
MAIN = "refs/heads/main"
STAGING = "refs/heads/" + BRANCH
REF = "refs/tags/" + TAG
TITLE = f"CueWire {TAG} — Native DSP and steadier playback"
NOTES = ROOT / "release" / (TAG + ".md")
SIGNERS = ROOT / "release" / "allowed_signers.txt"
ASSETS = (ARCHIVE, "release-manifest.json", "SHA256SUMS", "SHA256SUMS.sig")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(*cmd):
    return subprocess.check_output(cmd, cwd=ROOT, text=True).strip()


def run(*cmd, stdin=None):
    subprocess.run(cmd, cwd=ROOT, stdin=stdin, check=True)


def git(*args):
    return output("git", *args)


def signed_git(*args):
    return git("-c", "gpg.format=ssh", "-c", "gpg.ssh.program=ssh-keygen",
               "-c", f"gpg.ssh.allowedSignersFile={SIGNERS}", *args)


def api(path, *args):
    return json.loads(output("gh", "api", "--hostname", "github.com", f"repos/{REPO}/{path}", *args))


def remote_refs():
    lines = git("ls-remote", "--refs", "origin", MAIN, STAGING, REF)
    return {ref: oid for oid, ref in (row.split() for row in lines.splitlines())}


def preflight(candidate):
    check_revision(ROOT, candidate)
    head = git("rev-parse", "HEAD")
    if head != candidate:
        require(git("rev-parse", REF + "^{commit}") == head and
                git("show", "-s", "--format=%P", head) == candidate,
                "Check out the exact tested release candidate")
        signed_git("verify-tag", REF)
        signed_git("verify-commit", head)
    require(git("rev-parse", candidate + "^{tree}") != git("rev-parse", BASE + "^{tree}"),
            "Missing release metadata")
    urls = git("remote", "get-url", "--push", "--all", "origin").splitlines()
    require(len(urls) == 1 and urls[0].removesuffix(".git") in (
        "git@github.com:" + REPO, "https://github.com/" + REPO, "ssh://git@github.com/" + REPO),
        "Expected one GitHub push URL for " + REPO)
    remote = remote_refs()
    require(MAIN in remote and STAGING in remote, "Missing main or release branch")
    if REF not in remote:
        require(remote[STAGING] == candidate, "Remote release branch changed")
        run("git", "merge-base", "--is-ancestor", remote[MAIN], candidate)
    require(shutil.which("gh"), "Install GitHub CLI and authenticate with gh auth login first")
    repo = json.loads(output("gh", "api", "--hostname", "github.com", "repos/" + REPO))
    require(repo.get("permissions", {}).get("push"), "GitHub CLI needs release write access to " + REPO)
    runs = api(f"actions/workflows/ci.yml/runs?event=push&head_sha={candidate}&per_page=10")
    require(any(r["head_sha"] == candidate and r["head_branch"] == BRANCH and
                r["conclusion"] == "success" for r in runs["workflow_runs"]),
            "No successful CueWire CI run for this candidate")
    return remote


def verify_sums(folder):
    with (folder / "SHA256SUMS").open("rb") as sums:
        run("ssh-keygen", "-Y", "verify", "-n", "cuewire-release", "-f", SIGNERS,
            "-I", "quendoris", "-s", folder / "SHA256SUMS.sig", stdin=sums)


def verify_assets(folder, fresh):
    require(not folder.is_symlink() and {p.name for p in folder.iterdir()} == set(ASSETS),
            "Unexpected release directory contents")
    for name in ASSETS:
        path = folder / name
        require(path.is_file() and not path.is_symlink(), "Invalid asset " + name)
        if name != "SHA256SUMS.sig":
            require(sha(path) == sha(fresh / name), "Rebuild differs for " + name)
    verify_sums(folder)


def signing_key():
    # The maintainer's existing Git configuration can name an agent-backed
    # public key. The launcher never reads or exports private key material.
    key = git("config", "--path", "--get", "user.signingkey")
    require(Path(key).is_file(), "Set user.signingkey to the existing SSH signing key path")
    return key


def prepare(candidate, folder):
    require(not folder.is_symlink(), "Refusing symlink output")
    existing = not subprocess.run(["git", "show-ref", "--verify", "--quiet", REF], cwd=ROOT).returncode
    tree = git("rev-parse", candidate + "^{tree}")
    if existing:
        signed_git("verify-tag", REF)
        commit = git("rev-parse", REF + "^{commit}")
    elif folder.exists():
        manifest = folder / "release-manifest.json"
        require(manifest.is_file() and not manifest.is_symlink(), "Incomplete previous release")
        commit = json.loads(manifest.read_text())["commit"]
    else:
        # Seal the exact CI tree without amending shared history or staging local edits.
        commit = signed_git("-c", "user.signingkey=" + signing_key(), "commit-tree", "-S", tree,
                            "-p", candidate, "-m", f"release: sign CueWire {TAG} source tree")
    check_revision(ROOT, commit)
    require(git("show", "-s", "--format=%P", commit) == candidate, "Unexpected release parent")
    signed_git("verify-commit", commit)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".cuewire-sign-") as temp:
        fresh = Path(temp) / "assets"
        build(ROOT, fresh, commit)
        if not folder.exists():
            run("ssh-keygen", "-Y", "sign", "-f", signing_key(), "-n", "cuewire-release",
                fresh / "SHA256SUMS")
            verify_sums(fresh)
            fresh.rename(folder)
        else:
            verify_assets(folder, fresh)
    subject = f"CueWire {TAG} — source release"
    message = subject + "\n\nSHA256SUMS " + sha(folder / "SHA256SUMS")
    if not existing:
        signed_git("-c", "user.signingkey=" + signing_key(), "tag", "-s", "-m", message, TAG, commit)
    signed_git("verify-tag", REF)
    require(git("rev-parse", REF + "^{commit}") == commit and
            git("for-each-ref", "--format=%(contents:subject)%0a%0a%(contents:body)", REF) == message,
            "The signed tag does not match this commit and checksum file")
    return commit, git("rev-parse", REF)


def push_signed(remote, candidate, commit, tag):
    expected = {MAIN: commit, STAGING: commit, REF: tag}
    if REF not in remote:
        require(remote_refs() == remote and remote[STAGING] == candidate, "Remote changed before push")
        run("git", "push", "--atomic", "--no-follow-tags", "origin",
            f"{commit}:{MAIN}", f"{commit}:{STAGING}", f"{tag}:{REF}")
    require(remote_refs() == expected, "Remote tag or branches differ from the verified release")
    for kind, oid in (("commits", commit), ("tags", tag)):
        obj = api(f"git/{kind}/{oid}")
        require(obj["sha"] == oid and obj["verification"]["verified"] is True,
                "GitHub has not verified " + oid + ". Check GitHub signing keys and retry.")


def find_release():
    rows = [r for r in api("releases?per_page=100") if r["tag_name"] == TAG]
    require(len(rows) <= 1, "Ambiguous release")
    return rows[0] if rows else None


def check_remote(row, folder, notes):
    require(row["tag_name"] == TAG and row["name"] == TITLE and not row["prerelease"]
            and (row.get("body") or "").replace("\r\n", "\n").strip() == notes.strip(),
            "Unexpected release metadata")
    assets = {a["name"]: a for a in row["assets"]}
    require(len(assets) == len(row["assets"]) and set(assets) <= set(ASSETS),
            "Unexpected remote assets")
    for name, asset in assets.items():
        path = folder / name
        require(asset["state"] == "uploaded" and asset["size"] == path.stat().st_size
                and asset.get("digest") == "sha256:" + sha(path),
                "GitHub asset differs from the local release: " + name)
    return [name for name in ASSETS if name not in assets]


def publish(folder, commit, tag):
    notes = NOTES.read_text(encoding="utf-8")
    row = find_release()
    repo = "github.com/" + REPO
    if row is None:
        run("gh", "release", "create", TAG, "-R", repo, "--verify-tag", "--draft",
            "--target", commit, "--title", TITLE, "--notes-file", NOTES)
        row = find_release()
    require(row is not None, "Cannot see the GitHub draft")
    missing = check_remote(row, folder, notes)
    if row["draft"]:
        if missing:
            run("gh", "release", "upload", TAG, "-R", repo, *(folder / n for n in missing))
        draft = api(f"releases/{row['id']}")
        require(draft["draft"] and not check_remote(draft, folder, notes), "Incomplete draft")
        require(remote_refs().get(REF) == tag, "Tag changed before publication")
        api(f"releases/{row['id']}", "--method", "PATCH", "-F", "draft=false", "-f", "make_latest=true")
    public = api("releases/tags/" + TAG)
    require(public["id"] == row["id"] and not public["draft"] and
            not check_remote(public, folder, notes), "Published release verification failed")
    print(public["html_url"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", metavar="TESTED_COMMIT", required=True)
    candidate = parser.parse_args().publish
    os.umask(0o077)
    folder = ROOT.parent / f"CueWire-{TAG}-release"
    remote = preflight(candidate)
    if REF not in remote:
        require(find_release() is None, "A release or draft already exists without its tag")
    else:
        require(git("rev-parse", "--verify", REF) == remote[REF], "Local and remote tags differ")
    commit, tag = prepare(candidate, folder)
    print("Verified local assets in", folder, flush=True)
    push_signed(remote, candidate, commit, tag)
    publish(folder, commit, tag)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Release stopped: {exc}")
