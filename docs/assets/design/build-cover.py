#!/usr/bin/env python3
"""Build the publication SVG from the verified, unmodified hero PNG.
Requires Pillow, numpy, scipy, fonttools, and local DejaVu Sans Mono fonts.
No audio generation, no telemetry synthesis, no runtime integration.
"""
from pathlib import Path
from collections import defaultdict
import hashlib
import argparse
import numpy as np
from PIL import Image
from scipy import ndimage
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

ASSETS = Path(__file__).resolve().parents[1]
FONTDIR = Path('/usr/share/fonts/truetype/dejavu')
SOURCE_SHA = '2dc67e3eaba9d46951124fea7f280e60e4fff474555c09e145873832860d9e63'

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--font-dir',type=Path,default=FONTDIR)
    ap.add_argument('--source',type=Path,default=ASSETS/'screenshots/00-preview.png')
    ap.add_argument('--out',type=Path,default=ASSETS/'cover.svg')
    args=ap.parse_args()
    assert hashlib.sha256(args.source.read_bytes()).hexdigest()==SOURCE_SHA, 'Unexpected source PNG'
    im=np.array(Image.open(args.source).convert('RGB'))
    assert im.shape==(2160,3840,3)
    # Tight region excludes every terminal text label and panel border.
    # Background maximum is 51, all visible Braille dots above 52.
    crop=im[530:1300,80:3760]
    labels,n=ndimage.label(crop.max(axis=2)>52)
    sizes=np.bincount(labels.ravel())[1:]
    assert n==9412 and np.all(sizes==37), 'Unexpected source dot geometry'
    centers=ndimage.center_of_mass(np.ones(labels.shape), labels, np.arange(1,n+1))
    by_color=defaultdict(list)
    for y,x in centers:
        assert y==int(y) and x==int(x)
        rgb=tuple(crop[int(y),int(x)])
        by_color[rgb].append((x,y))
    # Outline local font glyphs; no font binaries embedded or redistributed.
    fonts={w:TTFont(args.font_dir/f) for w,f in [('regular','DejaVuSansMono.ttf'),('bold','DejaVuSansMono-Bold.ttf')]}
    def text(s,x,y,size,color,weight='regular',tracking=0,align='left'):
        font=fonts[weight]; cmap=font.getBestCmap(); gs=font.getGlyphSet(); scale=size/font['head'].unitsPerEm
        advances=[font['hmtx'][cmap[ord(c)]][0]*scale+tracking for c in s]
        width=sum(advances)-tracking
        if align=='right': x-=width
        elif align=='center': x-=width/2
        parts=[]
        for c,advance in zip(s,advances):
            pen=SVGPathPen(gs,ntos=lambda v: f'{v:.3f}'.rstrip('0').rstrip('.') or '0')
            gs[cmap[ord(c)]].draw(TransformPen(pen,(scale,0,0,-scale,x,y)))
            if pen.getCommands(): parts.append(pen.getCommands())
            x+=advance
        return f'<path fill="{color}" d="{" ".join(parts)}"/>'
    out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 620" width="1600" height="620" role="img" aria-labelledby="title desc">',
         '<title id="title">CUEWIRE / QUENDORIS</title>',
         '<desc id="desc">CueWire terminal soundboard. Decorative cover with 9412 colored dots extracted from the original live Diagnostics screenshot. M9.6e source preview.</desc>',
         '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#20373b"/><stop offset=".58" stop-color="#1b2b2f"/><stop offset="1" stop-color="#142427"/></linearGradient></defs>',
         '<rect width="1600" height="620" rx="20" fill="url(#bg)"/>',
         '<rect x="21" y="21" width="1558" height="578" rx="10" fill="none" stroke="#718c80" stroke-opacity=".36"/>',
         '<path d="M22 82V22H82 M1518 22H1578V82 M22 538V598H82 M1518 598H1578V538" stroke="#d3e08b" stroke-width="2" fill="none"/>',
         # Decorative skull echoes the block silhouette from the application.
         '<path d="M1160 62H1492V254H1431V350H1360V298H1292V350H1221V254H1160Z M1230 128V181H1290V128Z M1362 128V181H1422V128Z" fill="#d3e08b" opacity=".045" fill-rule="evenodd"/>',
         text('QUENDORIS  /  AUDIO',65,77,21,'#9bb3aa','regular',3),
         text('M9.6e  /  SOURCE PREVIEW',1535,77,20,'#9bb3aa',align='right'),
         text('CUEWIRE',60,195,125,'#d3e08b','bold',5),
         text('VOICE + MUSIC',1535,151,29,'#dce8e0','bold',1,align='right'),
         text('ONE VIRTUAL MICROPHONE',1535,185,20,'#9bb3aa',align='right'),
         '<path d="M65 221H1535" stroke="#718c80" stroke-opacity=".35"/>',
         '<path d="M65 402H1535" stroke="#718c80" stroke-opacity=".13" stroke-dasharray="2 8"/>',
         '<g transform="translate(65 249) scale(.4)">']
    # Isotropic transformation. Each source dot has exactly one SVG dot.
    # Original per-dot color is preserved; circles replace raster disks.
    for rgb,points in sorted(by_color.items()):
        color='#%02x%02x%02x'%rgb
        d=' '.join(f'M{x-3.4:.1f} {y:.0f}a3.4 3.4 0 1 0 6.8 0a3.4 3.4 0 1 0 -6.8 0Z' for x,y in points)
        out.append(f'<path fill="{color}" d="{d}"/>')
    out+=['</g>','<path d="M65 560H1535" stroke="#718c80" stroke-opacity=".35"/>',
          text('LIVE CANVAS  /  DIAGNOSTICS',65,585,17,'#9bb3aa'),
          '<circle cx="888" cy="579" r="4" fill="#ee696c"/>',text('VOICE',902,585,17,'#ee696c'),
          '<circle cx="1015" cy="579" r="4" fill="#69a2f4"/>',text('MUSIC',1029,585,17,'#69a2f4'),
          '<circle cx="1140" cy="579" r="4" fill="#e9d377"/>',text('OUTPUT',1154,585,17,'#e9d377'),
          text('PIPEWIRE / LINUX',1535,585,17,'#9bb3aa',align='right'),'</svg>']
    args.out.write_text('\n'.join(out)+'\n',encoding='utf-8')
    print(f'{n} original dots; {len(by_color)} colors; {args.out}')
    for name,font in fonts.items(): print(name,hashlib.sha256(Path(font.reader.file.name).read_bytes()).hexdigest() if hasattr(font.reader.file,'name') else 'local font')

if __name__=='__main__':main()
