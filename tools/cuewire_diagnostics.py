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


# M7.7c: a stationary latest-window view. This is an envelope of measured
# PCM, not a physical standing wave, synthetic oscillator, or spectrum.
FRAME_FLOOR=-48.0
OUTPUT_GOLD=(233,211,119)


def frame_columns(peaks:tuple[float,...],count:int)->tuple[float,...]:
    """Map one complete current window to the full width; no scrolling.

    Peak pooling preserves transients when shrinking. When expanding,
    nearest-bin replication adds no new measured detail.
    """
    if count<=0 or not peaks:
        return ()
    n=len(peaks)
    return tuple(max(peaks[x*n//count:max(x*n//count+1,(x+1)*n//count)])
                 for x in range(count))


def frame_extent(value:float,height:int)->int:
    """Fixed displayed dBFS scale; no per-frame normalization or AGC."""
    if value<=0 or height<=0:
        return 0
    scaled=max(0.,min(1.,(meter.dbfs(value)-FRAME_FLOOR)/(-FRAME_FLOOR)))
    return min(height,max(0,math.ceil(scaled*height)))


def frame_masks(peaks:tuple[float,...],width:int,height:int)->tuple[tuple[int,...],...]:
    if width<=0 or height<=0:
        return ()
    amps=frame_columns(peaks,width*2)
    if not amps:
        return tuple((0,)*width for _ in range(height))
    half=height*2
    extents=tuple(frame_extent(v,half) for v in amps)
    return tuple(tuple(
        sum(DOTS[dx][dy] for dx in range(2) for dy in range(4)
            if half-extents[x*2+dx]<=4*y+dy<half+extents[x*2+dx])
        for x in range(width)) for y in range(height))


def standing_wave(canvas:ui.Canvas,x:int,y:int,width:int,height:int,
                  peaks:tuple[float,...])->None:
    """Draw measured virtual output only, in gold, with a fixed center.

    The foreground tint varies with distance from the center. Dot
    geometry comes exclusively from the measured bin peaks.
    """
    for dy,row in enumerate(frame_masks(peaks,width,height)):
        for dx,bits in enumerate(row):
            if not bits:continue
            px,py=x+dx,y+dy
            if not (0<=px<canvas.width and 0<=py<canvas.height):continue
            bg=canvas.cells[py][px].bg
            center=1-abs((dy+.5)/height*2-1)
            alpha=.50+.45*center
            canvas.cell(px,py,chr(0x2800+bits),
                        ui.blend(bg,OUTPUT_GOLD,alpha),bold=False)


# Fixed display-only companding: quiet signals remain visible without
# flattening loud music at a large fixed linear gain.
FOLD_DISPLAY_K = 1000.0


def folded_display_amplitude(value:float)->float:
    """Odd, monotonic display mapping; zero stays zero, +/-1 stay +/-1."""
    magnitude=min(1.0,abs(value))
    return math.copysign(math.log1p(FOLD_DISPLAY_K*magnitude)/
                         math.log1p(FOLD_DISPLAY_K),value)


def folded_masks(half:tuple[float,...],width:int,height:int)->tuple[tuple[int,...],...]:
    """Signed even projection, fixed signed-log scale, no temporal animation.

    Each half-column selects the largest absolute measured projected
    sample in its spatial bin (sign retained); mirrored exactly.
    The plot is a sampled projection, not a physical resonator.
    """
    if width<=0 or height<=0:return ()
    if not half:return tuple((0,)*width for _ in range(height))
    if not all(math.isfinite(x) for x in half):raise ValueError("nonfinite projection")
    n=len(half)
    left=[max(half[i*n//width:max(i*n//width+1,(i+1)*n//width)],key=abs)
          for i in range(width)]
    points=left+left[::-1]
    rows=[[0]*width for _ in range(height)]
    for i,v in enumerate(points):
        y=round((1-folded_display_amplitude(v))*(4*height-1)/2)
        rows[y//4][i//2]|=DOTS[i%2][y%4]
    return tuple(tuple(row) for row in rows)


def folded_wave(canvas:ui.Canvas,x:int,y:int,width:int,height:int,
                half:tuple[float,...])->None:
    for dy,row in enumerate(folded_masks(half,width,height)):
        for dx,bits in enumerate(row):
            if bits and 0<=x+dx<canvas.width and 0<=y+dy<canvas.height:
                canvas.cell(x+dx,y+dy,chr(0x2800+bits),OUTPUT_GOLD)


VOICE_RED=(238,105,108)
MUSIC_BLUE=(105,162,244)


def edge_window(u:float)->float:
    """Fixed spatial taper; 6% residual measured signal at outer edge."""
    t=max(0.,min(1.,(u-.60)/.40))
    return .06+.94*(.5+.5*math.cos(math.pi*t))


def layer_masks(half:tuple[float,...],width:int,height:int)->tuple[tuple[int,...],...]:
    if width<=0 or height<=0:return ()
    if not half:return tuple((0,)*width for _ in range(height))
    if not all(math.isfinite(x) for x in half):raise ValueError("nonfinite projection")
    n=len(half)
    def warp(u):
        # 90% of measured half-window in central 78% of the screen.
        return .90*u/.78 if u<=.78 else .90+.10*(u-.78)/.22
    left=[]
    for i in range(width):
        u=1-i/width
        v=1-(i+1)/width
        a=min(n-1,max(0,int(n*(1-warp(u)))))
        b=min(n,max(a+1,int(n*(1-warp(v)))))
        x=max(half[a:b],key=abs)
        left.append(folded_display_amplitude(x)*edge_window((u+v)*.5))
    rows=[[0]*width for _ in range(height)]
    for i,value in enumerate(left+left[::-1]):
        y=round((1-value)*(4*height-1)/2)
        rows[y//4][i//2]|=DOTS[i%2][y%4]
    return tuple(tuple(row) for row in rows)


def layered_wave(canvas:ui.Canvas,x:int,y:int,width:int,height:int,
                 voice:tuple[float,...],music:tuple[float,...],output:tuple[float,...])->None:
    # A terminal cell supports one foreground color. Gold wins collisions;
    # do not merge red/blue dots into the measured gold contour.
    for half,color in ((voice,VOICE_RED),(music,MUSIC_BLUE),(output,OUTPUT_GOLD)):
        for dy,row in enumerate(layer_masks(half,width,height)):
            for dx,bits in enumerate(row):
                if not bits or not (0<=x+dx<canvas.width and 0<=y+dy<canvas.height):continue
                u=abs((dx+.5)/width*2-1)
                bg=canvas.cells[y+dy][x+dx].bg
                alpha=.20+.80*edge_window(u)
                canvas.cell(x+dx,y+dy,chr(0x2800+bits),ui.blend(bg,color,alpha))
