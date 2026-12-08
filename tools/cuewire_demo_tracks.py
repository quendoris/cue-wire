#!/usr/bin/env python3
"""Prepare exactly three demo WAVs in an existing empty directory.

Default: original synthetic 12 s signals with distinct modulation
patterns. Keep source WAV/FLAC/Ogg Vorbis in sources/ and importable
48 kHz stereo PCM16 WAV files at the root. Optionally use three user
supplied source files instead. No playback, no overwrite, no network.
"""
import argparse
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import wave

RATE = 48000
SECONDS = 12

def synth(path, kind):
    with wave.open(str(path),"wb") as out:
        out.setparams((2,2,RATE,0,"NONE","not compressed"))
        buf=bytearray()
        for i in range(RATE*SECONDS):
            t=i/RATE
            edge=min(1,t/.05,(SECONDS-t)/.05)
            if kind==0:
                env=.20+.80*(.5+.5*math.sin(math.tau*8*t))**3
                a=env*(.57*math.sin(math.tau*110*t)+.26*math.sin(math.tau*330*t)+.12*math.sin(math.tau*880*t))
            elif kind==1:
                env=.55+.30*math.sin(math.tau*5*t)+.15*math.sin(math.tau*13*t)
                a=env*(.47*math.sin(math.tau*220*t)+.28*math.sin(math.tau*277.18*t)+.18*math.sin(math.tau*329.63*t))
            else:
                env=.25+.75*(.5+.5*math.sin(math.tau*12*t))
                phase=math.tau*(140*t+15*t*t)
                a=env*(.65*math.sin(phase)+.23*math.sin(2.7*phase))
            right=.81*a+.12*env*math.sin(math.tau*(440+kind*73)*t)
            buf.extend(struct.pack("<hh",round(25000*edge*a),round(25000*edge*right)))
            if len(buf)>=65536:
                out.writeframesraw(buf);buf.clear()
        out.writeframesraw(buf)

def convert(source, dest, codec):
    subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-n",
                    "-i",str(source),"-map","0:a:0","-map_metadata","-1","-vn",
                    "-ar","48000","-ac","2","-c:a",codec,str(dest)],check=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--inputs",nargs=3,type=Path,metavar=("A","B","C"))
    a=p.parse_args()
    root=a.directory
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or any(root.iterdir()):
        p.error("Use an existing empty absolute non-symlink directory")
    if not shutil.which("ffmpeg"):p.error("ffmpeg is required")
    if a.inputs and not all(x.is_file() for x in a.inputs):p.error("All three inputs must exist")
    names=("01-Pulse","02-Harmonics","03-Sweep")
    with tempfile.TemporaryDirectory(prefix=".prepare-",dir=root) as tmp:
        work=Path(tmp)
        src=work/"sources";src.mkdir()
        for i,name in enumerate(names):
            if a.inputs:
                original=a.inputs[i].resolve()
                # Retain only a controlled copy name; the original is untouched.
                original_copy=src/(f"{i+1:02d}-original"+original.suffix.lower())
                shutil.copyfile(original,original_copy)
                convert(original_copy,work/(name+".wav"),"pcm_s16le")
            else:
                raw=work/(name+"-raw.wav")
                synth(raw,i)
                suffix,codec=((".wav","pcm_s16le"),(".flac","flac"),(".ogg","libvorbis"))[i]
                original=src/(name+suffix)
                convert(raw,original,codec)
                convert(original,work/(name+".wav"),"pcm_s16le")
                raw.unlink()
        if any(x!=work for x in root.iterdir()):
            raise RuntimeError("Destination changed during preparation")
        # No replacement of pre-existing paths. Publish originals and WAVs
        # only after all conversions succeeded.
        (root/"sources").mkdir()
        for item in src.iterdir():os.link(item,root/"sources"/item.name)
        for name in names:os.link(work/(name+".wav"),root/(name+".wav"))
    print("Prepared 3 WAV tracks in",root)
    print("Original formats retained in",root/"sources")

if __name__=="__main__":main()
