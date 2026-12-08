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
