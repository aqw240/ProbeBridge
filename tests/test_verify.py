import csv
import tempfile
import unittest
from pathlib import Path

from probebridge.solver import solve
from probebridge.verify import audit_data, verify, write_plan
from tests.test_contact import example


class ReadbackTests(unittest.TestCase):
    def test_gate(self):
        for name, status in [
            ("rotate", "REUSE"),
            ("eco", "MODIFY"),
            ("crowded", "MODIFY"),
            ("blocked", "BLOCKED"),
        ]:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                p = example(name)
                s = solve(p)
                target = Path(tmp) / "plan.csv"
                write_plan(target, s)
                check = verify(p, target)
                self.assertTrue(check["valid"], check["errors"])
                self.assertEqual(check["complete"], name != "blocked")
                data = audit_data(p, s, check)
                self.assertEqual(data["status"], status)
                if name == "eco":
                    self.assertEqual(check["retire"], ["P05", "P06", "P07"])
                    self.assertEqual(check["pairs"], 28)
                    self.assertAlmostEqual(check["min_pitch_mm"], 6)

    def test_corrupt_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = example("eco")
            target = Path(tmp) / "plan.csv"
            for column, value in (
                ("net", "BAD"),
                ("pad_id", "bad"),
                ("x_mm", "10"),
                ("pcb_x_mm", "2"),
                ("old_socket", "P01"),
                ("margin_mm", "1"),
                ("action", "KEEP"),
            ):
                write_plan(target, solve(p))
                with target.open(encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.reader(f))
                rows[2][rows[0].index(column)] = value
                with target.open("w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerows(rows)
                self.assertFalse(verify(p, target)["valid"], column)
