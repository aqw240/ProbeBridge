import math
import tempfile
import unittest
from pathlib import Path

from probebridge.board import MM, load_board
from probebridge.geometry import Grid, box_depth, fit
from probebridge.records import InputError

ROOT = Path(__file__).resolve().parents[1] / "examples"


class GeometryTests(unittest.TestCase):
    def test_rotation(self):
        a, b = (load_board(ROOT / p) for p in ("base", "rotate"))

        def anchors(board):
            return {p.ref: p.at for p in board.pads if p.drilled}

        t = fit(anchors(a), anchors(b), 0.01)
        self.assertAlmostEqual(t.angle, 90)
        for p in a.pads:
            q = b.lookup(p.ref)
            self.assertLess(math.dist(t.forward(p.at), q.at), 1e-6)
            self.assertLess(math.dist(t.inverse(q.at), p.at), 1e-6)

    def test_refuse_ambiguous_datum(self):
        pts = dict(a=(0, 0), b=(10, 0), c=(0, 10))
        for c in [(0, -10), (0, 9), (5, 0)]:
            with self.assertRaises(InputError):
                fit(pts, dict(pts, c=c), 0.05)

    def test_rounded_land(self):
        self.assertAlmostEqual(box_depth(0, 0, 2, 1, 0.2), 1)
        self.assertAlmostEqual(box_depth(1.8, 0.8, 2, 1, 0.2), 0.2)
        self.assertLess(box_depth(2, 1, 2, 1, 0.2), 0)
        g = Grid(2)
        g.add((-0.1, 3), "a")
        self.assertIn("a", g.near((0.2, 2.9), 0.4))

    def test_bottom_footprint(self):
        data = r"""{"type":"DOCHEAD"}||{"docType":"FOOTPRINT","uuid":"fp","client":"1"}|
{"type":"PAD","id":"e1"}||{"num":"5","centerX":16.54,"centerY":9,"padAngle":30,"layerId":1,"defaultPad":{"padType":"RECT","width":15,"height":12},"padType":"NORMAL"}|
{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"pcb","client":"2"}|
{"type":"ATTR","id":"x1"}||{"parentId":"x","key":"Footprint","value":"fp"}|
{"type":"ATTR","id":"x2"}||{"parentId":"x","key":"Designator","value":"TP6"}|
{"type":"COMPONENT","id":"x"}||{"layerId":2,"angle":90,"x":100,"y":50}|
{"type":"PAD_NET","id":"[\"PAD_NET\",\"x\",\"5\",\"e1\"]"}||{"padNet":"BUS"}|"""
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "fp.epcb2"
            file.write_text(data, encoding="utf-8")
            p = load_board(file).lookup("TP6.5")
            self.assertEqual((p.uid, p.net, p.angle, p.side), ("xe1", "BUS", 60, "bottom"))
            self.assertAlmostEqual(p.at[0], MM * 109)
            self.assertAlmostEqual(p.at[1], MM * 66.54)
