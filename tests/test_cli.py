import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from probebridge.__main__ import main
from probebridge.export import render_report
from probebridge.verify import safe_cell


class CliTests(unittest.TestCase):
    def call(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main(list(map(str, args)))

    def test_strict_reuse_and_stale_drawing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertEqual(self.call("demo", "eco", "-o", tmp, "--require-reuse"), 2)
            svg = folder / "fixture-top.svg"
            self.assertTrue(ET.parse(svg).getroot().attrib["width"].endswith("mm"))
            html = (folder / "report.html").read_text(encoding="utf-8")
            self.assertNotIn("@@SCRIPT@@", html)
            self.assertIn("P05", html)
            self.assertEqual(self.call("demo", "rotate", "-o", tmp, "--require-reuse"), 0)
            self.assertEqual(self.call("demo", "blocked", "-o", tmp), 2)
            self.assertFalse(svg.exists())
            doc = json.loads((folder / "audit.json").read_text(encoding="utf-8"))
            self.assertFalse(doc["verification"]["complete"])

    def test_unowned_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.csv"
            path.write_text("other data", encoding="utf-8")
            self.assertEqual(self.call("demo", "rotate", "-o", tmp), 1)
            self.assertEqual(path.read_text(encoding="utf-8"), "other data")

    def test_escape(self):
        untrusted = "</script><b>board</b>"
        self.assertNotIn(untrusted, render_report({"net": untrusted}))
        self.assertEqual(safe_cell("+3V3"), "'+3V3")
        self.assertEqual(safe_cell("VBUS"), "VBUS")
