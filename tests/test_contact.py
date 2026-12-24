import unittest
from dataclasses import replace
from pathlib import Path

from probebridge.board import load_board
from probebridge.config import Rules, Zone, read_fixture
from probebridge.contact import Surface, prepare
from probebridge.records import InputError

ROOT = Path(__file__).resolve().parents[1] / "examples"


def example(case, **changes):
    return prepare(
        load_board(ROOT / "base"),
        load_board(ROOT / case),
        read_fixture(ROOT / "fixture.csv"),
        replace(Rules.load(ROOT / "rules.json"), **changes),
    )


class ContactTests(unittest.TestCase):
    def test_eco(self):
        p = example("eco")
        self.assertEqual(
            [v.code for v in p.hits.values()],
            "OK WRONG_NET WRONG_NET OK MARGIN MISS MARGIN OK".split(),
        )
        self.assertEqual(p.hits["P02"].actual, "GND")
        self.assertEqual(p.hits["P03"].actual, "VBAT")
        self.assertAlmostEqual(p.hits["P05"].margin, -0.1)
        self.assertAlmostEqual(p.hits["P07"].margin, -0.09)
        self.assertEqual(p.choices["P02"][0].source, "P03")
        self.assertEqual(p.choices["P05"][0].ref, "B5")
        self.assertFalse(example("eco", allow_rewire=False).choices["P02"])

    def test_forbidden(self):
        p = example("crowded", keepouts=(Zone("top", (6, 22, 7, 24)),))
        self.assertEqual(len(p.choices["P01"]), 1)
        self.assertIn("KEEP_OUT", p.excluded["P01"])
        self.assertEqual(example("blocked").hits["P08"].code, "FACE")
        self.assertIn("NO_NET", example("blocked").excluded["P04"])

    def test_no_unsafe_fallback(self):
        p = example("rotate")
        pad = p.old.lookup("T1")

        def check(**change):
            board = replace(p.old, pads=[replace(pad, **change)])
            return Surface(board, p.rules).evaluate(pad.at, "top", pad.net, None).code

        self.assertEqual(check(mask=None), "MASK")
        self.assertEqual(check(mask=-0.45), "MARGIN")
        self.assertEqual(check(special=True), "SPECIAL")
        self.assertEqual(check(drilled=True), "HOLE")
        self.assertEqual(check(test=False), "NOT_TEST")
        self.assertEqual(check(side="bottom"), "FACE")
        with self.assertRaisesRegex(InputError, "基准针表"):
            prepare(p.old, p.new, [replace(p.probes[0], net="GND")], p.rules)
        other = replace(pad, uid="bad", net="BUS", at=(11, 23))
        board = replace(p.old, pads=[pad, other])
        hit = Surface(board, p.rules).evaluate(pad.at, "top", pad.net, None)
        self.assertEqual(hit.code, "ADJACENT")
