#!/usr/bin/env python3
"""Build a source-only, commit-bound CueWire distribution; no network or installs."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import tomllib

VERSION = '0.2.0'
TAG = 'v' + VERSION
ARCHIVE = f'CueWire-{TAG}-source.tar.gz'
BASE = '1a2040e227a56353dddd0c8028bc26c84c00fbac'
ALLOWED_CHANGES = {
    'Cargo.toml', 'Cargo.lock', 'src/lib.rs', 'README.md', 'README.ru.md',
    'docs/user-guide.md', 'docs/user-guide.ru.md', 'docs/release-dependencies.md',
    'docs/research/source-release.md', 'release/allowed_signers.txt', f'release/{TAG}.md',
    'tools/build_source_release.py', 'tools/publish_release.py',
    'tests/test_cuewire_release.py', '.github/workflows/ci.yml',
}
SUFFIXES = {'.py','.md','.rs','.c','.json','.png','.sh','.h','.lean','.yml','.lock','.txt','.toml','.svg','.lua'}
SPECIAL = {'.gitignore','LICENSE','run','docs/assets/SHA256SUMS','formal/lean-toolchain',
           'docs/.nojekyll','docs/index.html','docs/ru/index.html','docs/pages.css','docs/sitemap.xml'}

def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args])

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def check_revision(root,commit):
    if not re.fullmatch('[0-9a-f]{40}',commit):
        raise ValueError('Expected a full commit ID')
    if git(root,'rev-parse',commit+'^{tree}')!=git(root,'rev-parse','HEAD^{tree}'):
        raise ValueError('Release tree differs from checkout')
    subprocess.run(['git','-C',str(root),'merge-base','--is-ancestor',BASE,commit],check=True)
    changed=set(git(root,'diff','--name-only','-z',BASE,commit).decode().strip('\0').split('\0'))- {''}
    if not changed <= ALLOWED_CHANGES: raise ValueError(f'Unreviewed changes since acceptance: {sorted(changed-ALLOWED_CHANGES)}')
    if git(root,'status','--porcelain','--untracked-files=no'): raise ValueError('Tracked working tree/index is not clean')
    def read(rev,path):
        return git(root,'show',f'{rev}:{path}').decode('utf-8')
    cargo=tomllib.loads(read(commit,'Cargo.toml'))['package']
    packages=tomllib.loads(read(commit,'Cargo.lock'))['package']
    if (cargo.get('name')!='cuewire' or cargo.get('version')!=VERSION or
            packages!=[{'name':'cuewire','version':VERSION}]):
        raise ValueError('Cargo package and lock must match the source release')
    # A release updates CLI help, never the protocol or the mixer.
    def without_help(rev):
        before,rest=read(rev,'src/lib.rs').split('pub const HELP: &str = ',1)
        return before,rest.split('\n#[derive(',1)[1]
    if without_help(BASE)!=without_help(commit):
        raise ValueError('Library changes outside CLI help require new acceptance')

def build(root,out,commit=None):
    if commit is None: commit=git(root,'rev-parse','HEAD').decode().strip()
    check_revision(root,commit)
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
    for required in ['run','LICENSE','tools/prepare_release_wheels.py','tools/cuewire_dsp.c',
                     'tools/cuewire_dsp_worker.c','src/pcm_live/transport.rs',*ALLOWED_CHANGES]:
        if required not in entries: raise ValueError('Missing '+required)
    if entries['run'][0]!='100755': raise ValueError('Launcher must be executable')
    prefix=f'CueWire-{TAG}/'
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    archive=out/ARCHIVE
    with tempfile.TemporaryDirectory(prefix='cuewire-pack-') as d:
        tar=Path(d)/'source.tar'
        with tar.open('wb') as f: subprocess.run(['git','-C',str(root),'-c','tar.umask=0002','archive','--format=tar','--prefix='+prefix,commit],stdout=f,check=True)
        seen=set(); files=[]
        with tarfile.open(tar,'r:') as t:
            for m in t:
                if (m.name!=prefix.rstrip('/') and not m.name.startswith(prefix)) or '..' in PurePosixPath(m.name).parts:
                    raise ValueError('Unexpected archive prefix')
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
    manifest={'schema':1,'version':VERSION,'kind':'source-only','commit':commit,
              'tree':git(root,'rev-parse',commit+'^{tree}').decode().strip(),
              'accepted_base':BASE,'archive':archive.name,'archive_sha256':sha(archive),
              'file_count':len(files),'files':sorted(files,key=lambda x:x['path'])}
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
