"""Display-only coverage of measured even-projection magnitudes.

No oscillator, noise generator, audio gain, or time-dependent geometry.
Coordinates are sampled at Braille dot centers. A filled lobe denotes
magnitude coverage, not additional measured PCM samples.
"""
from __future__ import annotations
import math

DOTS=((1,2,4,64),(8,16,32,128))
RED=(238,105,108)
BLUE=(105,162,244)
PURPLE=(191,113,239)
GOLD=(233,211,119)


def taper(u:float)->float:
    t=max(0.,min(1.,(u-.60)/.40))
    return .06+.94*(.5+.5*math.cos(math.pi*t))


def profile(half,width:int)->tuple[float,...]:
    """Even, nonnegative display extent; linear interpolation of measured
    magnitudes, fixed signed-log magnitude scale, spatial taper only."""
    if width<=0 or not half:return ()
    if not all(math.isfinite(v) for v in half):raise ValueError("nonfinite projection")
    n=len(half)
    # Smooth magnitudes with a fixed symmetric 3-tap kernel, reflecting
    # endpoints. Never normalize to the current frame.
    a=[abs(v) for v in half]
    a=[(a[max(0,i-1)]+2*a[i]+a[min(n-1,i+1)])/4 for i in range(n)]
    left=[]
    for i in range(width):
        u=1-(i+.5)/width
        q=.90*u/.78 if u<=.78 else .90+.10*(u-.78)/.22
        p=(1-q)*(n-1)
        j=int(p);f=p-j
        v=a[j]*(1-f)+a[min(j+1,n-1)]*f
        left.append(math.log1p(1000*min(1.,v))/math.log1p(1001)*taper(u))
    return tuple(left+left[::-1])


def mask(extent,width:int,height:int,*,outline=False):
    if width<=0 or height<=0:return ()
    rows=[[0]*width for _ in range(height)]
    if not extent:return tuple(tuple(r) for r in rows)
    if len(extent)!=2*width:raise ValueError("extent width mismatch")
    for x,e in enumerate(extent):
        if e<=0:continue
        # Quantize coverage to symmetric pairs around the half-dot axis.
        count=min(2*height,max(0,math.floor(e*2*height+.5)))
        if not count:continue
        positions=(2*height-count,2*height+count-1) if outline else range(2*height-count,2*height+count)
        for y in positions:rows[y//4][x//2]|=DOTS[x%2][y%4]
    return tuple(tuple(r) for r in rows)


def coverage(voice,music,output,width:int,height:int):
    """Return one Braille mask and RGB foreground per occupied cell.

    Union all real layer geometry. Actual dot overlap selects purple;
    disjoint colors within a cell are population-weighted. Gold output
    contour has priority because the terminal cannot color individual dots.
    """
    v=mask(profile(voice,width),width,height)
    m=mask(profile(music,width),width,height)
    o=mask(profile(output,width),width,height,outline=True)
    result=[]
    for y in range(max(0,height)):
        row=[]
        for x in range(max(0,width)):
            red,blue,gold=v[y][x],m[y][x],o[y][x]
            bits=red|blue|gold
            if gold:color=GOLD
            elif bits:
                counts=((red&~blue).bit_count(),(blue&~red).bit_count(),(red&blue).bit_count())
                total=sum(counts)
                color=tuple(round(sum(n*c[k] for n,c in zip(counts,(RED,BLUE,PURPLE)))/total) for k in range(3))
            else:color=None
            row.append((bits,color))
        result.append(tuple(row))
    return tuple(result)
