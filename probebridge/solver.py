"""Partition the probe conflict graph and solve each component by branch and bound."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import dist

from .contact import Option, Problem
from .geometry import EPS, Grid
from .records import InputError

ZERO = (0, 0, 0, 0, 0, 0)


def value(option, required):
    # Integer micrometres keep tie-breaking stable across floating-point platforms.
    return (
        int(required),
        1,
        int(option.action == "KEEP"),
        int(option.action != "DRILL"),
        -round(1000 * option.travel),
        round(1000 * option.margin),
    )


def plus(a, b):
    return tuple(x + y for x, y in zip(a, b))


@dataclass
class Solution:
    selected: dict[str, Option]
    greedy: dict[str, Option]
    score: tuple
    optimal: bool
    nodes: int
    components: int
    edges: int
    conflicts: dict[str, list[str]]
    unresolved: dict[str, list[str]]
    upper_required: int


def graph(choices, pitch):
    """Options of the same channel are exclusive by construction, no clique needed."""
    adj = {k: set() for k in choices}
    clash = defaultdict(set)
    pads = defaultdict(list)
    grid = Grid(pitch)
    edges = 0
    for ch, options in choices.items():
        for opt in options:
            neighbors = set(pads[opt.pad])
            neighbors.update(
                p
                for p in grid.near(opt.at, pitch)
                if p.side == opt.side and dist(p.at, opt.at) < pitch - EPS
            )
            for other in neighbors:
                if other.channel == ch:
                    continue
                edges += 1
                if edges > 400000:
                    raise InputError("候选冲突边超过 400000。请减少备选点或锁定已知通道")
                clash[opt].add(other)
                clash[other].add(opt)
                adj[ch].add(other.channel)
                adj[other.channel].add(ch)
            pads[opt.pad].append(opt)
            grid.add(opt.at, opt)
    return adj, clash


def components(adj):
    done = set()
    for root in adj:
        if root in done:
            continue
        todo = [root]
        done.add(root)
        group = []
        while todo:
            cur = todo.pop()
            group.append(cur)
            for nxt in sorted(adj[cur] - done, reverse=True):
                todo.append(nxt)
                done.add(nxt)
        yield sorted(group)


def greedy(order, choices, clash):
    """Control: first feasible position per channel, no backtracking."""
    taken, blocked = {}, set()
    for key in order:
        for opt in choices[key]:
            if opt not in blocked:
                taken[key] = opt
                blocked.update(clash[opt])
                break
    return taken


def solve(problem: Problem) -> Solution:
    required = {p.channel: p.required or p.locked for p in problem.probes}
    choices = problem.choices
    adj, clash = graph(choices, problem.rules.pitch_mm)
    naive = greedy(choices, choices, clash)
    cost = {o: value(o, required[ch]) for ch in choices for o in choices[ch]}

    def score(picks):
        result = ZERO
        for opt in picks.values():
            result = plus(result, cost[opt])
        return result

    def priority(ch):
        return (not required[ch], len(choices[ch]), -len(adj[ch]), ch)

    solution, pending = {}, set()
    groups = list(components(adj))
    nodes = upper = 0
    for group in groups:
        seed = greedy(sorted(group, key=priority), choices, clash)
        ordinary = {k: naive[k] for k in group if k in naive}
        best = max([seed, ordinary], key=score)
        best_score = score(best)
        # An optimistic bound drops remaining pairwise conflicts. The lexicographic
        # sum of per-channel maxima cannot be worse than any feasible continuation.
        todo = [(group, {}, set(), ZERO)]
        while todo and nodes < problem.rules.node_limit:
            remaining, picks, blocked, current = todo.pop()
            nodes += 1
            if current > best_score:
                best, best_score = picks, current
            bound, active = current, {}
            for k in remaining:
                options = [o for o in choices[k] if o not in blocked]
                if not options:
                    continue
                active[k] = options
                bound = plus(bound, max(cost[o] for o in options))
            if bound <= best_score:
                continue
            key = min(active, key=lambda k: (not required[k], len(active[k]), -len(adj[k]), k))
            options = active.pop(key)
            rest = list(active)
            # Try omitting even a mandatory channel, so a partial solution is
            # informative when full coverage is impossible. It cannot pass the gate.
            todo.append((rest, picks, blocked, current))
            for opt in sorted(options, key=cost.get):
                todo.append(
                    (rest, {**picks, key: opt}, blocked | clash[opt], plus(current, cost[opt]))
                )
        if todo:
            pending.update(group)
            upper += sum(int(required[k]) for k in group if choices[k])
        else:
            upper += best_score[0]
        solution.update(best)

    solution = {k: solution[k] for k in choices if k in solution}
    unresolved = {}
    conflicts = {}
    for key in choices:
        blockers = {
            b.channel for opt in choices[key] for b in clash[opt] if solution.get(b.channel) == b
        }
        if blockers:
            conflicts[key] = sorted(blockers)
        if key in solution:
            continue
        reasons = set(problem.excluded[key])
        if blockers:
            reasons.add("PITCH")
        if key in pending:
            reasons.add("BUDGET")
        unresolved[key] = sorted(reasons)
    return Solution(
        solution,
        naive,
        score(solution),
        not pending,
        nodes,
        len(groups),
        sum(map(len, clash.values())) // 2,
        conflicts,
        unresolved,
        upper,
    )
