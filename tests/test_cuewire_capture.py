import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import cuewire_tui as ui
import cuewire_capture as capture

class CaptureTests(unittest.TestCase):
    def test_exact_cell_snapshot_and_distinct_publications(self):
        try:
            from PIL import Image
            fonts=capture.font_paths()
        except (ImportError,ValueError) as exc:
            self.skipTest(str(exc))
        c=ui.Canvas(8,4,0)
        c.cell(0,0,"A",(255,255,255),bg=(10,20,30),bold=True)
        c.cell(1,0," ",(100,110,120),bg=(40,50,60))
        c.mark_cursor(1,0)
        before=c.ansi()
        with tempfile.TemporaryDirectory() as d, patch.object(capture,"font_paths",return_value=fonts):
            one=capture.capture_canvas(c,d,live=True,tab=5,size=(320,180))
            two=capture.capture_canvas(c,d,live=True,tab=5,size=(320,180))
            self.assertNotEqual(one,two)
            record=json.loads((one/"manifest.json").read_text())
            self.assertEqual(record["kind"],"rendered-live-canvas")
            self.assertEqual(record["tab_index"],5)
            self.assertEqual(record["png"]["sha256"],hashlib.sha256((one/"frame.png").read_bytes()).hexdigest())
            self.assertEqual(record["canvas_sha256"],json.loads((two/"manifest.json").read_text())["canvas_sha256"])
            x,y,_,_=record["geometry"]["viewport"]
            cw=record["geometry"]["cell_width"]
            with Image.open(one/"frame.png") as img:
                self.assertEqual(img.size,(320,180))
                self.assertEqual(img.getpixel((x+cw+1,y+1)),(100,110,120))
            self.assertEqual(c.ansi(),before)
            self.assertEqual(len(list(Path(d).iterdir())),2)

    def test_f12_terminal_sequence(self):
        self.assertEqual(ui.KeyReader().feed(b"\x1b[24~"),["F12"])

    def test_all_256_braille_patterns(self):
        try:
            from PIL import Image
        except ImportError as exc:
            self.skipTest(str(exc))
        # Independent Unicode bit numbering in row-major order.
        bits_by_row=((1,8),(2,16),(4,32),(64,128))
        for cw,ch in ((4,8),(7,14),(24,48),(31,62)):
            for bits in range(256):
                mask=capture.braille_mask(bits,cw,ch)
                for y,flags in enumerate(bits_by_row):
                    for x,flag in enumerate(flags):
                        cx=(2*x+1)*cw//4
                        cy=(2*y+1)*ch//8
                        self.assertEqual(mask.getpixel((cx,cy)),255 if bits&flag else 0,
                                         (cw,ch,bits,x,y))
                # Every painted pixel must belong to a selected dot tile.
                for py in range(ch):
                    for px in range(cw):
                        if mask.getpixel((px,py)):
                            self.assertTrue(bits&bits_by_row[min(3,py*4//ch)][min(1,px*2//cw)])
                if not bits:self.assertIsNone(mask.getbbox())

    def test_render_braille_preserves_fg_bg_and_blank_cells(self):
        try:
            fonts=capture.font_paths()
            from PIL import Image
        except (ImportError,ValueError) as exc:
            self.skipTest(str(exc))
        c=ui.Canvas(4,2,0)
        fg,bg=(220,120,50),(20,40,60)
        c.cell(0,0,chr(0x2800+129),fg,bg=bg)
        c.cell(1,0,chr(0x2800),fg,bg=bg)
        before=c.ansi()
        img,g=capture.render(c,fonts,(96,96))
        x,y,_,_=g["viewport"];cw=g["cell_width"];ch=g["cell_height"]
        self.assertEqual(img.getpixel((x+cw//4,y+ch//8)),fg)
        self.assertEqual(img.getpixel((x+3*cw//4,y+7*ch//8)),fg)
        self.assertEqual(img.getpixel((x+cw//4,y+3*ch//8)),bg)
        self.assertEqual(set(img.crop((x+cw,y,x+2*cw,y+ch)).getdata()),{bg})
        self.assertEqual(c.ansi(),before)
