"""Explicit online maintainer preparation only; never called by ./run."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile
import shutil

ROOT=Path(__file__).resolve().parents[1]
RELEASE=ROOT/"release"
LOCK=RELEASE/"wheels-cp314-linux-x86_64.json"

def main():
    if sys.version_info[:2]!=(3,14) or platform.machine()!="x86_64" or sys.platform!="linux" or sys.implementation.name!="cpython":
        raise RuntimeError("This initial wheel pack targets CPython 3.14 Linux x86_64")
    if RELEASE.is_symlink():raise RuntimeError("Refuse symlink release")
    dest=RELEASE/"wheels"
    if dest.exists() or dest.is_symlink():raise RuntimeError("Wheel pack already exists; never overwrite")
    pins=json.loads(LOCK.read_text())
    tmp=Path(tempfile.mkdtemp(prefix=".wheels-",dir=RELEASE))
    try:
        env={k:v for k,v in os.environ.items() if not k.startswith("PIP_")}
        env.update(PIP_CONFIG_FILE=os.devnull,PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable,"-I","-m","pip","--isolated","--disable-pip-version-check",
            "download","--index-url","https://pypi.org/simple","--only-binary=:all:","--no-deps",
            "--no-cache-dir","--require-hashes","-r",str(RELEASE/"requirements-cp314-linux-x86_64.lock"),
            "--dest",str(tmp)],env=env,check=True)
        for name,row in pins.items():
            wheel=tmp/row["filename"]
            with wheel.open("rb") as stream:actual=hashlib.file_digest(stream,"sha256").hexdigest()
            if actual!=row["sha256"]:raise RuntimeError("Wheel digest mismatch")
            # Preserve full wheel metadata and bundled license notices for review.
            out=tmp/"notices"/name
            out.mkdir(parents=True)
            with zipfile.ZipFile(wheel) as z:
                count=0
                for member in z.infolist():
                    parts=Path(member.filename).parts
                    if member.is_dir() or not parts or not parts[0].endswith(".dist-info"):continue
                    if any(p in ("..","/") for p in parts):raise RuntimeError("Invalid wheel metadata path")
                    if parts[-1] in ("METADATA","WHEEL") or "licenses" in parts or parts[-1].upper().startswith(("LICENSE","COPYING","NOTICE")):
                        target=out.joinpath(*parts)
                        target.parent.mkdir(parents=True,exist_ok=True)
                        target.write_bytes(z.read(member));count+=1
                if not count:raise RuntimeError("No metadata found")
        shutil.copyfile(LOCK,tmp/"wheels.json")
        tmp.rename(dest)
        print("Verified local wheel pack:",dest)
        print("Review notices before distribution. No package installed.")
    finally:
        if tmp.exists():shutil.rmtree(tmp)

if __name__=="__main__":main()
