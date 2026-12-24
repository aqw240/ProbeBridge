from dataclasses import replace
from itertools import combinations, product
from math import dist
from random import Random
from unittest import TestCase

from probebridge.contact import Option, prepare
from probebridge.geometry import EPS
from probebridge.solver import ZERO, plus, solve, value
from tests.test_contact import example


class SolverTests(TestCase):
    def test_greedy_trap(self):
        s = solve(example("crowded"))
        self.assertEqual((len(s.greedy), len(s.selected)), (7, 8))
        self.assertEqual(s.selected["P01"].ref, "B1")
        self.assertEqual(s.selected["P02"].ref, "T2")
        self.assertTrue(s.optimal)
        self.assertEqual(s.edges, 1)
        self.assertEqual(s.conflicts["P01"], ["P02"])

    def test_blocked(self):
        s = solve(example("blocked"))
        self.assertEqual((s.score[0], s.upper_required), (6, 6))
        self.assertIn("NO_NET", s.unresolved["P04"])
        self.assertIn("FACE", s.unresolved["P08"])

    def test_search_budget(self):
        s = solve(example("eco", node_limit=1))
        self.assertFalse(s.optimal)
        self.assertLessEqual(s.score[0], s.upper_required)

    def test_locked_socket(self):
        p = example("crowded")
        p.probes[0] = replace(p.probes[0], locked=True)
        s = solve(prepare(p.old, p.new, p.probes, p.rules))
        self.assertEqual(s.score[0], 7)
        self.assertEqual(s.selected["P01"].action, "KEEP")
        self.assertIn("PITCH", s.unresolved["P02"])

    def test_required_before_optional(self):
        from probebridge.config import Zone

        p = example("crowded", keepouts=(Zone("top", (6, 22, 7, 24)),))
        p.probes[0] = replace(p.probes[0], required=False)
        result = solve(prepare(p.old, p.new, p.probes, p.rules))
        self.assertEqual(result.score[:2], (7, 7))
        self.assertNotIn("P01", result.selected)
        self.assertIn("P02", result.selected)

    def test_brute_force_oracle(self):
        # Independent pairwise feasibility check over all combinations; no grid,
        # decomposition, incumbent or pruning shared with the algorithm.
        rng = Random(240)
        p = example("base", pitch_mm=2.1)
        for _ in range(80):
            probes = [replace(a, required=bool(rng.getrandbits(1))) for a in p.probes[:5]]
            choices = {}
            for probe in probes:
                k = probe.channel
                choices[k] = []
                for j in range(rng.randrange(1, 4)):
                    at = rng.randrange(6), rng.randrange(5)
                    name = f"{k}/{j}"
                    choices[k].append(
                        Option(
                            k,
                            probe.net,
                            "top",
                            at,
                            at,
                            name,
                            name,
                            "DRILL" if j else "KEEP",
                            "",
                            0.2,
                            j,
                        )
                    )
            prob = replace(p, probes=probes, choices=choices)
            actual = solve(prob)
            best = ZERO
            for assignment in product(*([None, *opts] for opts in choices.values())):
                picks = [o for o in assignment if o]
                if any(
                    dist(a.at, b.at) < prob.rules.pitch_mm - EPS for a, b in combinations(picks, 2)
                ):
                    continue
                objective = ZERO
                for a, o in zip(probes, assignment):
                    if o:
                        objective = plus(objective, value(o, a.required))
                best = max(best, objective)
            self.assertTrue(actual.optimal)
            self.assertEqual(actual.score, best)
