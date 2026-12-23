"""The rounded-corner meter judges drawn pictures: a smooth outline passes, the known defects fail."""
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
MEASURE = ROOT / "tools/round-check/measure.mjs"
GROUND, LINE = (17, 17, 17), (240, 138, 148)
BOX = {"name": "pill", "x": 20, "y": 20, "w": 150, "h": 60, "r": 18}
W, H = 190, 100


def inside(px, py, x, y, w, h, r):
    """Is the point in the rounded rectangle?"""
    if not (x <= px <= x + w and y <= py <= y + h):
        return False
    cx = min(max(px, x + r), x + w - r)
    cy = min(max(py, y + r), y + h - r)
    return (px - cx) ** 2 + (py - cy) ** 2 <= r * r


def picture(stroke, smooth=True, zoom=1):
    """Rows of pixels: the box outlined `stroke` wide (0 fills it), drawn at 1/zoom size and blown up."""
    b, n = BOX, 5 if smooth else 1
    def shape(px, py):
        px, py = px * zoom, py * zoom
        if not inside(px, py, b["x"], b["y"], b["w"], b["h"], b["r"]):
            return False
        return not stroke or not inside(px, py, b["x"] + stroke, b["y"] + stroke, b["w"] - 2 * stroke, b["h"] - 2 * stroke, b["r"] - stroke)
    small = []
    for y in range(H // zoom):
        row = []
        for x in range(W // zoom):
            hits = sum(shape(x + (i + 0.5) / n, y + (j + 0.5) / n) for i in range(n) for j in range(n))
            row.append(tuple(round(g + (l - g) * hits / (n * n)) for g, l in zip(GROUND, LINE)))
        small.append(row)
    return [[small[y // zoom][x // zoom] for x in range(W)] for y in range(H)]


def png(rows):
    raw = b"".join(b"\0" + bytes(v for p in row for v in p) for row in rows)
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class RoundCheckTests(unittest.TestCase):
    def judge(self, rows, stroke):
        with tempfile.TemporaryDirectory() as tmp:
            shot, boxes = Path(tmp) / "shot.png", Path(tmp) / "boxes.json"
            shot.write_bytes(png(rows))
            box = dict(BOX, stroke=stroke, strokeColor=list(LINE)) if stroke else dict(BOX, fill=[*LINE, 1])
            boxes.write_text(json.dumps([box]), encoding="utf-8")
            done = subprocess.run(["node", str(MEASURE), str(shot), str(boxes)], capture_output=True, text=True)
        return done.returncode, done.stdout

    def test_two_pixel_outline_passes(self):
        code, out = self.judge(picture(2), 2)
        self.assertEqual(code, 0, out)
        self.assertIn("4 corners measured", out)

    def test_one_pixel_outline_fails(self):
        code, out = self.judge(picture(1), 1)
        self.assertEqual(code, 1, out)
        self.assertIn("at least 2 device pixels", out)

    def test_outline_without_anti_aliasing_fails(self):
        code, out = self.judge(picture(2, smooth=False), 2)
        self.assertEqual(code, 1, out)
        self.assertIn("hard-edged", out)

    def test_shape_drawn_small_and_scaled_up_fails(self):
        code, out = self.judge(picture(0, zoom=2), 0)
        self.assertEqual(code, 1, out)

    def test_smooth_filled_shape_passes(self):
        code, out = self.judge(picture(0), 0)
        self.assertEqual(code, 0, out)

    def test_picture_close_to_a_filled_curve_is_not_blur(self):
        self.assertEqual(self.judge(self.with_picture(1), 0)[0], 0)
        code, out = self.judge(self.with_picture(2), 0)
        self.assertEqual(code, 1, out)

    @staticmethod
    def with_picture(zoom):
        """The filled shape holding a dark picture that ends 2 px inside its curve."""
        b, rows = BOX, picture(0, zoom=zoom)
        return [[(0, 0, 40) if inside(x + 0.5, y + 0.5, b["x"] + 2, b["y"] + 2, b["w"] - 4, b["h"] - 4, b["r"] - 2) else p for x, p in enumerate(row)] for y, row in enumerate(rows)]

    def test_nothing_measured_is_not_a_pass(self):
        flat = [[GROUND] * W for _ in range(H)]
        code, out = self.judge(flat, 2)
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
