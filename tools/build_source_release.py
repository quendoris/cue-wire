#!/usr/bin/env python3
"""Build a source-only, commit-bound CueWire distribution; no network or installs."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile

BASE = '473c8f9d18653b33089be07f16acae593abb86bd'
ALLOWED_CHANGES = {'README.md','README.ru.md','docs/research/clean-install-evidence.md','docs/research/release-review.md','tools/build_source_release.py'}
SUFFIXES = {'.py','.md','.rs','.c','.json','.png','.sh','.h','.lean','.yml','.lock','.txt','.toml','.svg','.lua'}
SPECIAL = {'.gitignore','LICENSE','run','docs/assets/SHA256SUMS','formal/lean-toolchain'}

def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args])

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def build(root,out):
    commit=git(root,'rev-parse','HEAD').decode().strip()
    subprocess.run(['git','-C',str(root),'merge-base','--is-ancestor',BASE,commit],check=True)
    changed=set(git(root,'diff','--name-only','-z',BASE,commit).decode().strip('\0').split('\0'))- {''}
    if not changed <= ALLOWED_CHANGES: raise ValueError(f'Unreviewed changes since acceptance: {sorted(changed-ALLOWED_CHANGES)}')
    if git(root,'status','--porcelain','--untracked-files=no'): raise ValueError('Tracked working tree/index is not clean')
    entries={}
    for row in git(root,'ls-tree','-rz','-l',commit).split(b'\0'):
        if not row: continue
        meta,name=row.split(b'\t',1); mode,typ,oid,size=meta.decode().split(); name=name.decode('utf-8')
        p=PurePosixPath(name)
        if mode not in ('100644','100755') or typ!='blob' or p.is_absolute() or '..' in p.parts or any(c in name for c in '\r\n\t'):
            raise ValueError(f'Unexpected tree entry: {name}')
        if p.suffix not in SUFFIXES and name not in SPECIAL: raise ValueError(f'Unreviewed file type: {name}')
        if any(part in {'.audit','.git','__pycache__','target','wheels','voice-cpp','voice-gentle','voice-restored'} for part in p.parts): raise ValueError(f'Forbidden path: {name}')
        entries[name]=(mode,oid,int(size))
    for required in ['run','LICENSE','Cargo.toml','Cargo.lock','tools/prepare_release_wheels.py','docs/research/release-review.md','docs/research/clean-install-evidence.md']:
        if required not in entries: raise ValueError('Missing '+required)
    prefix='CueWire-v0.1.0/'
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    archive=out/'CueWire-v0.1.0-source.tar.gz'
    with tempfile.TemporaryDirectory(prefix='cuewire-pack-') as d:
        tar=Path(d)/'source.tar'
        with tar.open('wb') as f: subprocess.run(['git','-C',str(root),'archive','--format=tar','--prefix='+prefix,commit],stdout=f,check=True)
        seen=set(); files=[]
        with tarfile.open(tar,'r:') as t:
            for m in t:
                if not m.name.startswith(prefix.rstrip('/')): raise ValueError('Unexpected archive prefix')
                if m.isdir(): continue
                if not m.name.startswith(prefix): raise ValueError('Unexpected archive file')
                name=m.name[len(prefix):]
                if not m.isfile() or name not in entries or name in seen: raise ValueError('Unexpected archive member: '+name)
                mode,oid,size=entries[name]
                if m.size!=size or bool(m.mode&0o111)!=(mode=='100755'): raise ValueError('Metadata mismatch: '+name)
                b=t.extractfile(m).read()
                blob=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
                if blob!=oid: raise ValueError('Git blob mismatch: '+name)
                seen.add(name); files.append({'path':name,'bytes':size,'git_blob':oid,'sha256':hashlib.sha256(b).hexdigest(),'mode':mode})
        if seen!=set(entries): raise ValueError('Missing tree files: '+str(sorted(set(entries)-seen)))
        with tar.open('rb') as src,archive.open('xb') as dest,gzip.GzipFile(filename='',mode='wb',fileobj=dest,mtime=0,compresslevel=9) as gz:
            while block:=src.read(1024*1024): gz.write(block)
    manifest={'schema':1,'version':'0.1.0','kind':'source-only','commit':commit,'accepted_base':BASE,'archive':archive.name,'archive_sha256':sha(archive),'file_count':len(files),'files':sorted(files,key=lambda x:x['path'])}
    manifest_path=out/'release-manifest.json'
    manifest_path.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    (out/'SHA256SUMS').write_text(''.join(f'{sha(p)}  {p.name}\n' for p in (archive,manifest_path)),encoding='utf-8')
    print('Commit:',commit);print('Files:',len(files));print('Archive:',archive);print('Size:',archive.stat().st_size);print('Git tree and archive contents: MATCH')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    out=a.output.resolve()
    if out==root or root in out.parents: p.error('Output must be outside the checkout')
    build(root,out)
