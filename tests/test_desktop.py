import tempfile
import unittest
from pathlib import Path

from desktop import SAMPLES, Desktop, proposed
from probebridge.board import load_board


class DesktopTests(unittest.TestCase):
    def test_readback_uses_open_report_and_rejects_swaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Desktop(tmp)
            v = app.start("eco")["value"]
            out = app.analyze(v["rows"], v["settings"])["value"]
            path = Path(out["directory"]) / "plan.csv"
            result = app._verify_file(path)
            self.assertTrue(result["valid"] and result["complete"])
            self.assertEqual(result["pairs"], 28)
            swapped = Path(tmp) / "误改.csv"
            swapped.write_text(
                path.read_text(encoding="utf-8-sig").replace("VBAT,", "GND,"), encoding="utf-8"
            )
            self.assertFalse(app._verify_file(swapped)["valid"])
            app.start("manual")
            with self.assertRaises(ValueError):
                app._verify_file(path)

    def test_standalone_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Desktop(tmp)
            for name, status in (
                ("rotate", "REUSE"),
                ("crowded", "MODIFY"),
                ("blocked", "BLOCKED"),
                ("eco", "MODIFY"),
            ):
                v = app.start(name)["value"]
                result = app.analyze(v["rows"], v["settings"])["value"]
                self.assertEqual(result["status"], status)
                folder = Path(result["directory"])
                self.assertEqual(
                    (folder / "report.html").read_text(encoding="utf-8"), result["html"]
                )
                for f in ("fixture.csv", "rules.json", "plan.csv", "audit.json"):
                    self.assertTrue((folder / f).is_file())
            self.assertEqual(len(list(Path(tmp).iterdir())), 4)

    def test_change_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Desktop(tmp)
            v = app.start("crowded")["value"]
            v["settings"]["keepouts"] = [{"side": "top", "rect": [6, 22, 7, 24]}]
            self.assertEqual(app.analyze(v["rows"], v["settings"])["value"]["status"], "BLOCKED")
            v["settings"]["pitch_mm"] = 1.8
            self.assertEqual(app.analyze(v["rows"], v["settings"])["value"]["status"], "MODIFY")
            v["rows"][0][1] = "BAD"
            self.assertIn("基准针表", app.analyze(v["rows"], v["settings"])["error"])

    def test_no_sample_in_manual_mode(self):
        app = Desktop()
        app.start("eco")
        self.assertFalse(app.start("manual")["value"]["rows"])
        self.assertIn("error", app.analyze([], {}))
        anchors, rows = proposed(load_board(SAMPLES / "base"), load_board(SAMPLES / "rotate"))
        self.assertEqual(anchors, ["H1", "H2", "H3"])
        self.assertEqual(len(rows), 8)

    def test_catalogue_is_from_current_project(self):
        app = Desktop()
        app.start("blocked")
        old, new = [app.catalogue(side)["value"] for side in ("old", "new")]
        self.assertEqual(len(old), 19)
        self.assertFalse(any(p["net"] == "OUT" for p in new))
        self.assertTrue(any(p["side"] == "bottom" and p["net"] == "STATUS" for p in new))
        self.assertFalse(next(p for p in old if p["ref"] == "T4")["datum"])
        app.start("manual")
        self.assertIn("error", app.catalogue("old"))
