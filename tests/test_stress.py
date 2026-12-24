import tempfile
import unittest
from pathlib import Path

from tools.check_editor import unique_pads
from tools.stress import benchmark


class IndependentChecks(unittest.TestCase):
    def test_component_duplicates(self):
        self.assertEqual(unique_pads([["pad1", "A"], ["pad1", "A"]]), [["pad1", "A"]])
        with self.assertRaises(RuntimeError):
            unique_pads([["pad1", "A"], ["pad1", "B"]])

    def test_128_channels(self):
        with tempfile.TemporaryDirectory() as root:
            result = benchmark(Path(root), 64, 1)
            self.assertEqual((result["greedy"], result["joint"]), (64, 128))
            self.assertEqual(result["verified_pairs"], 8128)
            self.assertTrue(result["optimal"])
