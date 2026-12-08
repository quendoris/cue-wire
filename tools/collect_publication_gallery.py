#!/usr/bin/env python3
"""Collect original publication PNGs and manifests into one private review gallery."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

ROOT=Path(__file__).resolve().parents[1]
TABS=("overview","devices","bindings","library","mixer","diagnostics")
SOURCES=("publication-screens","publication-screens-v2")

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def inventory(audit):
    from PIL import Image
    rows=[]
    for source in SOURCES:
        root=audit/source
        if root.is_symlink() or not root.is_dir():
            raise ValueError("Missing or unsafe capture directory: "+str(root))
        for folder in sorted(root.iterdir()):
            if folder.name.startswith(".pending-"):continue
            if folder.is_symlink() or not folder.is_dir():
                raise ValueError("Unexpected capture entry: "+str(folder))
            png,manifest=folder/"frame.png",folder/"manifest.json"
            if any(p.is_symlink() or not p.is_file() for p in (png,manifest)):
                raise ValueError("Incomplete capture: "+str(folder))
            m=json.loads(manifest.read_text(encoding="utf-8"))
            tab=m.get("tab_index")
            if type(tab) is not int or not 0<=tab<len(TABS):
                raise ValueError("Unknown workspace tab: "+str(folder))
            version=m.get("generator")
            if version not in ("cuewire-canvas-capture/0.1","cuewire-canvas-capture/0.2"):
                raise ValueError("Unknown capture renderer: "+str(folder))
            if m.get("kind")!="rendered-live-canvas" or m.get("schema")!=1:
                raise ValueError("Not a schema-1 live capture: "+str(folder))
            record=m["png"]
            digest=sha(png)
            if record["file"]!="frame.png" or record["sha256"]!=digest or record["bytes"]!=png.stat().st_size:
                raise ValueError("PNG manifest mismatch: "+str(folder))
            with Image.open(png) as img:
                if img.format!="PNG" or img.size!=(3840,2160) or img.size!=(m["pixel_width"],m["pixel_height"]):
                    raise ValueError("Not an original 4K PNG: "+str(folder))
                img.verify()
            rows.append((tab,m["captured_utc"],source,folder,version,digest))
    if not rows:raise ValueError("No completed captures")
    return sorted(rows,key=lambda r:(r[0],r[1],r[2],r[3].name))

def collect(audit):
    rows=inventory(audit)
    dest=audit/"publication-gallery"
    if dest.exists() or dest.is_symlink():
        raise ValueError("Gallery already exists; refusing to overwrite: "+str(dest))
    tmp=Path(tempfile.mkdtemp(prefix=".gallery-",dir=audit))
    try:
        (tmp/"manifests").mkdir()
        (tmp/"selected").mkdir()
        lines=["filename\ttab\trenderer\treview\tsha256\toriginal"]
        counts={}
        for tab,stamp,source,folder,version,digest in rows:
            counts[tab]=counts.get(tab,0)+1
            v=version.rsplit("/",1)[1].replace(".","")
            name=f"{tab+1:02d}-{TABS[tab]}-{counts[tab]:02d}-v{v}"
            png=tmp/(name+".png")
            shutil.copyfile(folder/"frame.png",png)
            shutil.copyfile(folder/"manifest.json",tmp/"manifests"/(name+".json"))
            if sha(png)!=digest:
                raise ValueError("Copy verification failed: "+str(png))
            review="legacy-graph-review" if tab==5 and version.endswith("/0.1") else "visual-review"
            lines.append("\t".join((png.name,TABS[tab],version,review,digest,str(folder.relative_to(audit)))))
        (tmp/"index.tsv").write_text("\n".join(lines)+"\n",encoding="utf-8")
        (tmp/"SHA256SUMS").write_text("".join(f"{sha(p)}  {p.relative_to(tmp)}\n" for p in sorted([*tmp.glob("*.png"),*(tmp/"manifests").glob("*.json"),tmp/"index.tsv"])),encoding="utf-8")
        # The destination must not exist; no old gallery is overwritten.
        if dest.exists() or dest.is_symlink():raise ValueError("Gallery appeared during preparation")
        tmp.rename(dest)
    finally:
        if tmp.exists():shutil.rmtree(tmp)
    print("Verified original captures:",len(rows))
    for tab,n in sorted(counts.items()):print(f"  {TABS[tab]}: {n}")
    print("Gallery:",dest)
    return dest

if __name__=="__main__":
    try:collect(ROOT/".audit")
    except (OSError,ValueError,KeyError,ImportError) as exc:
        raise SystemExit("ERROR: "+str(exc)) from exc
