"""Read-only dot-matrix display of bounded measured peak envelopes.

One Braille cell = 2x4 dots. This is a symmetric log-amplitude
envelope, not a signed oscilloscope waveform. No synthetic samples,
interpolation across missing history or writes to audio settings.
"""
from __future__ import annotations

import math
import cuewire_tui as ui
import cuewire_meters as meter

DOTS=((1,2,4,64),(8,16,32,128))
FLOOR=-60.0


def columns(history:tuple[float,...],count:int)->tuple[float|None,...]:
    """Fixed six-second horizontal scale, max-pool bins when downsampling."""
    if count<=0:return ()
    samples=(None,)*max(0,meter.HISTORY_BINS-len(history))+tuple(history[-meter.HISTORY_BINS:])
    size=len(samples)
    result=[]
    for x in range(count):
        start=x*size//count
        end=max(start+1,(x+1)*size//count)
        values=[v for v in samples[start:end] if v is not None]
        result.append(max(values) if values else None)
    return tuple(result)


def extent(value:float|None,height:int)->int:
    if value is None or value<=0 or height<=0:return 0
    scaled=max(0.,min(1.,(meter.dbfs(value)-FLOOR)/(-FLOOR)))
    return min(height,max(0,math.ceil(scaled*height)))


def masks(history:tuple[float,...],width:int,height:int)->tuple[tuple[int,...],...]:
    if width<=0 or height<=0:return ()
    amplitudes=columns(history,width*2)
    half=height*2
    result=[]
    for y in range(height):
        row=[]
        for x in range(width):
            bits=0
            for dx in range(2):
                value=amplitudes[2*x+dx]
                n=extent(value,half)
                for dy in range(4):
                    pos=4*y+dy
                    if n and half-n<=pos<half+n:
                        bits|=DOTS[dx][dy]
            row.append(bits)
        result.append(tuple(row))
    return tuple(result)


def wave(canvas:ui.Canvas,x:int,y:int,width:int,height:int,
         history:tuple[float,...],color:tuple[int,int,int],mono:bool=False)->None:
    """Blend foreground with existing background; preserve every bg cell."""
    if width<=0 or height<=0:return
    rows=masks(history,width,height)
    for dy,row in enumerate(rows):
        for dx,bits in enumerate(row):
            if not bits:continue
            px,py=x+dx,y+dy
            if not (0<=px<canvas.width and 0<=py<canvas.height):continue
            bg=canvas.cells[py][px].bg
            # Bright core, muted perimeter and gently brighter newest data.
            center=1-abs((dy+.5)/height*2-1)
            alpha=.40+.35*center+.20*(dx/max(1,width-1))
            fg=ui.blend(bg,color,alpha)
            canvas.cell(px,py,chr(0x2800+bits),fg,bold=False)
