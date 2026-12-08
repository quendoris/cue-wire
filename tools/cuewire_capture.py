"""Explicit capture of the already rendered CueWire Canvas (not desktop pixels).

Pillow is optional and only imported on demand. No graph, audio, input
device, settings, or background process is touched. The cell renderer
uses a separate font, so this is faithful state re-rendering rather than
pixel-identical terminal-emulator capture.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime, timezone
from uuid import uuid4

SIZE = (3840, 2160)

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def font_paths():
    explicit = (os.environ.get("CUEWIRE_CAPTURE_FONT"),
                os.environ.get("CUEWIRE_CAPTURE_BOLD_FONT"))
    if any(explicit):
        if not all(explicit):
            raise ValueError("Set both CUEWIRE_CAPTURE_FONT and CUEWIRE_CAPTURE_BOLD_FONT")
        paths = tuple(Path(p).expanduser() for p in explicit)
        if not all(p.is_file() for p in paths):
            raise ValueError("Capture font file not found")
        return paths
    for root in (Path("/usr/share/fonts/TTF"),
                 Path("/usr/share/fonts/truetype/dejavu")):
        paths = (root/"DejaVuSansMono.ttf", root/"DejaVuSansMono-Bold.ttf")
        if all(p.is_file() for p in paths):
            return paths
    raise ValueError("Install DejaVu Sans Mono or provide both capture font paths")

# Unicode Braille bit order, also used by cuewire_diagnostics.DOTS.
BRAILLE_DOTS = ((1, 2, 4, 64), (8, 16, 32, 128))

def braille_mask(bits, cw, ch):
    """Rasterize actual 2x4 dot occupancy, independently of font coverage."""
    from PIL import Image, ImageDraw
    if not 0 <= bits <= 255 or cw < 4 or ch < 8:
        raise ValueError("Invalid Braille mask or cell geometry")
    mask = Image.new("L", (cw, ch))
    draw = ImageDraw.Draw(mask)
    radius = min(cw // 8, ch // 16)
    for col, flags in enumerate(BRAILLE_DOTS):
        for row, bit in enumerate(flags):
            if bits & bit:
                x = (2*col+1)*cw//4
                y = (2*row+1)*ch//8
                if radius:
                    draw.ellipse((x-radius,y-radius,x+radius,y+radius), fill=255)
                else:
                    draw.point((x,y), fill=255)
    return mask

def render(canvas, fonts, size=SIZE):
    from PIL import Image, ImageDraw, ImageFont
    width, height = size
    cols, rows = canvas.width, canvas.height
    if not (0 < cols <= 512 and 0 < rows <= 256):
        raise ValueError("Unsupported canvas dimensions")
    cw = min(width//cols, height//(2*rows))
    if cw < 4:
        raise ValueError("Too many terminal cells for requested image")
    ch = 2*cw
    x0, y0 = (width-cols*cw)//2, (height-rows*ch)//2
    fs = max(1, int(cw/0.60))
    while fs > 1:
        loaded = [ImageFont.truetype(str(p), fs) for p in fonts]
        if all(f.getlength("M") <= cw and sum(f.getmetrics()) <= ch for f in loaded):
            break
        fs -= 1
    else:
        loaded = [ImageFont.truetype(str(p), 1) for p in fonts]
    img = Image.new("RGB", size, (20,32,36))
    draw = ImageDraw.Draw(img)
    masks = {}
    for y, row in enumerate(canvas.cells):
        for x, cell in enumerate(row):
            fg, bg = (cell.bg,cell.fg) if cell.cursor else (cell.fg,cell.bg)
            px, py = x0+x*cw, y0+y*ch
            draw.rectangle((px,py,px+cw-1,py+ch-1), fill=bg)
            if cell.char == " ":
                continue
            key = (cell.char, bool(cell.bold))
            if key not in masks:
                if len(cell.char) == 1 and 0x2800 <= ord(cell.char) <= 0x28ff:
                    mask = braille_mask(ord(cell.char)-0x2800, cw, ch)
                else:
                    font = loaded[int(key[1])]
                    ascent, descent = font.getmetrics()
                    baseline = (ch-ascent-descent)//2 + ascent
                    mask = Image.new("L", (cw,ch))
                    ImageDraw.Draw(mask).text(((cw-font.getlength(cell.char))/2,baseline),
                                              cell.char,font=font,fill=255,anchor="ls")
                masks[key] = mask
            img.paste(fg, (px,py,px+cw,py+ch), masks[key])
    return img, {"cell_width":cw,"cell_height":ch,"font_px":fs,
                 "viewport":[x0,y0,cols*cw,rows*ch]}

def capture_canvas(canvas, directory, *, live, tab, size=SIZE):
    """One explicit capture, unique directory; publish only complete pair."""
    from PIL import __version__ as pillow_version
    root = Path(directory).expanduser()
    if not root.is_absolute() or root.is_symlink():
        raise ValueError("Capture directory must be absolute, not a symlink")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    fonts = font_paths()
    img, geometry = render(canvas, fonts, size)
    cells = [[(c.char,c.fg,c.bg,c.bold,c.cursor) for c in row] for row in canvas.cells]
    encoded = json.dumps(cells,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    timestamp = datetime.now(timezone.utc)
    name = timestamp.strftime("%Y%m%dT%H%M%S.%fZ")+"-"+uuid4().hex[:8]
    tmp = Path(tempfile.mkdtemp(prefix=".pending-",dir=root))
    final = root/name
    try:
        png = tmp/"frame.png"
        img.save(png,format="PNG")
        manifest = {"schema":1,"generator":"cuewire-canvas-capture/0.2",
                    "kind":"rendered-live-canvas" if live else "rendered-demo-canvas",
                    "captured_utc":timestamp.isoformat(),"tab_index":tab,
                    "columns":canvas.width,"rows":canvas.height,
                    "pixel_width":size[0],"pixel_height":size[1],
                    "geometry":geometry,"pillow":pillow_version,
                    "font_sha256":[digest(p) for p in fonts],
                    "canvas_sha256":hashlib.sha256(encoded).hexdigest(),
                    "png":{"file":"frame.png","bytes":png.stat().st_size,"sha256":digest(png)}}
        (tmp/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        for p in tmp.iterdir():
            with p.open("rb") as stream: os.fsync(stream.fileno())
        tmp.rename(final)
    finally:
        if tmp.exists(): shutil.rmtree(tmp)
    return final
