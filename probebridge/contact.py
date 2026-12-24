"""Project old needles onto a new board and enumerate admissible placements."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import dist, hypot

from .board import Board
from .config import Probe, Rules
from .geometry import EPS, Alignment, Grid, Point
from .records import InputError

WHY = {
    "OK": "可原位保留",
    "WRONG_NET": "落在其他网络",
    "MISS": "原位无焊盘",
    "FACE": "测试面不符",
    "MARGIN": "接触余量不足",
    "KEEP_OUT": "进入禁入区",
    "ADJACENT": "针尖可能碰到邻盘",
    "MASK": "阻焊规则未给定",
    "NOT_TEST": "未批准作测试点",
    "HOLE": "不支持孔中心落针",
    "SPECIAL": "特殊分层焊盘",
    "LOCKED": "针位已锁定",
    "PITCH": "针距或焊盘冲突",
    "OLD_HOLE": "与原孔距离不足",
    "NO_NET": "新版无此网络焊盘",
    "NO_REWIRE": "禁止改接旧孔",
    "BUDGET": "已达搜索上限",
}


@dataclass(frozen=True)
class Hit:
    code: str
    pad: str = ""
    ref: str = ""
    actual: str = ""
    margin: float | None = None
    neighbor: str = ""


@dataclass(frozen=True)
class Option:
    channel: str
    net: str
    side: str
    at: Point  # original fixture coordinates
    target: Point  # new board coordinates
    pad: str
    ref: str
    action: str
    source: str  # occupied old socket, empty for a new drilling
    margin: float
    travel: float


class Surface:
    def __init__(self, board: Board, rules: Rules, residual=0.0):
        self.rules = rules
        self.radius = rules.radius + residual
        self.extra = {
            board.lookup(n).uid
            for n in rules.extra_pads
            if any(n in (p.ref, p.uid) for p in board.pads)
        }
        self.extent = max(hypot(p.width, p.height) / 2 for p in board.pads)
        self.index = Grid(max(1, self.extent, self.radius))
        self.by_net = defaultdict(list)
        for pad in board.pads:
            self.index.add(pad.at, pad)
            if pad.net:
                self.by_net[pad.net].append(pad)

    def evaluate(self, tip: Point, side: str, expected: str, fixture: Point | None):
        nearby = []
        other = False
        for p in self.index.near(tip, self.extent + self.radius + EPS):
            if p.side not in (side, "multi"):
                other |= p.depth(tip) >= -EPS and p.net == expected
            elif p.outer_depth(tip) >= -self.radius - EPS:
                nearby.append((p, p.depth(tip)))
        inside = [(p, depth) for p, depth in nearby if depth >= -EPS]
        if not inside:
            return Hit("FACE" if other else "MISS")
        # Prefer identifying a short to a different land, even for overlapping pads.
        p, depth = max(inside, key=lambda pair: (pair[0].net != expected, pair[1]))
        mask = self.rules.mask_default_mm if p.mask is None else p.mask
        margin = None if mask is None else depth + min(mask, 0) - self.radius

        def result(code, neighbor=""):
            return Hit(code, p.uid, p.ref, p.net, margin, neighbor)

        if p.net != expected:
            return result("WRONG_NET")
        if p.drilled or p.side == "multi":
            return result("HOLE")
        if p.special:
            return result("SPECIAL")
        if not p.test and p.uid not in self.extra:
            return result("NOT_TEST")
        if margin is None:
            return result("MASK")
        if margin < -EPS:
            return result("MARGIN")
        for adj, _ in nearby:
            if adj.uid != p.uid and adj.net != p.net:
                return result("ADJACENT", adj.ref or adj.uid)
        if fixture is not None and any(
            z.touches(side, fixture, self.radius) for z in self.rules.keepouts
        ):
            return result("KEEP_OUT")
        return result("OK")


@dataclass
class Problem:
    old: Board
    new: Board
    rules: Rules
    probes: list[Probe]
    transform: Alignment
    before: dict[str, Hit]
    hits: dict[str, Hit]
    choices: dict[str, list[Option]]
    excluded: dict[str, dict[str, int]]


def prepare(old: Board, new: Board, probes: list[Probe], rules: Rules) -> Problem:
    transform = rules.align(old, new)
    baseline = Surface(old, rules)
    target = Surface(new, rules, transform.residual)
    sockets, before, hits = Grid(rules.pitch_mm), {}, {}
    occupied = set()
    reuse = defaultdict(list)
    for probe in probes:
        ch = probe.channel
        for prev in sockets.near(probe.at, rules.pitch_mm):
            if prev.side == probe.side and dist(prev.at, probe.at) < rules.pitch_mm - EPS:
                raise InputError(f"原针表 {prev.channel} 和 {ch} 不满足最小针距")
        sockets.add(probe.at, probe)
        was = baseline.evaluate(probe.at, probe.side, probe.net, None)
        if was.code != "OK":
            raise InputError(f"基准针表 {ch} 不可信 · {WHY[was.code]}，核查旧版坐标、网络与约束")
        if was.pad in occupied:
            raise InputError(f"{ch} 与其他通道重复使用同一基准焊盘")
        occupied.add(was.pad)
        before[ch] = was
        q = transform.forward(probe.at)
        hit = target.evaluate(q, probe.side, probe.net, probe.at)
        hits[ch] = hit
        if hit.actual:
            reuse[hit.actual, probe.side].append(probe)
    choices, excluded = {}, {}
    total_options = 0
    for probe in probes:
        ch = probe.channel
        rejected = Counter()
        unique = {}

        def consider(at: Point, source: str):
            if any(
                s.locked
                and s.channel != ch
                and s.side == probe.side
                and dist(s.at, at) < rules.pitch_mm - EPS
                for s in sockets.near(at, rules.pitch_mm)
            ):
                rejected["LOCKED"] += 1
                rejected["PITCH"] += 1
                return
            q = transform.forward(at)
            hit = target.evaluate(q, probe.side, probe.net, at)
            if hit.code != "OK":
                rejected[hit.code] += 1
                return
            action = "KEEP" if source == ch else ("REWIRE" if source else "DRILL")
            key = (round(at[0], 8), round(at[1], 8))
            unique[key] = Option(
                ch,
                probe.net,
                probe.side,
                at,
                q,
                hit.pad,
                hit.ref,
                action,
                source,
                hit.margin,
                dist(at, probe.at),
            )

        consider(probe.at, ch)
        if not target.by_net.get(probe.net):
            rejected["NO_NET"] += 1
        if probe.locked:
            rejected["LOCKED"] += 1
        else:
            for socket in reuse[probe.net, probe.side]:
                if socket == probe:
                    continue
                if rules.allow_rewire and not socket.locked:
                    consider(socket.at, socket.channel)
                else:
                    rejected["LOCKED" if socket.locked else "NO_REWIRE"] += 1
            for p in target.by_net[probe.net]:
                if p.side not in ("multi", probe.side):
                    rejected["FACE"] += 1
                    continue
                if not p.test and p.uid not in target.extra:
                    rejected["NOT_TEST"] += 1
                    continue
                at = transform.inverse(p.at)
                # Drills are output in mm, at 1 µm resolution; validate rounded locations.
                at = tuple(round(x, 3) for x in at)
                near = [
                    s
                    for s in sockets.near(at, rules.min_drill_mm)
                    if s.side == probe.side and dist(s.at, at) < rules.min_drill_mm - EPS
                ]
                if near:
                    if all(dist(s.at, at) > EPS for s in near):
                        rejected["OLD_HOLE"] += 1
                    continue
                consider(at, "")
        choices[ch] = sorted(
            unique.values(),
            key=lambda c: (
                c.action != "KEEP",
                c.action == "DRILL",
                round(c.travel, 6),
                -round(c.margin, 6),
                c.ref,
                c.at,
            ),
        )
        excluded[ch] = dict(rejected)
        total_options += len(unique)
        if total_options > 60000:
            raise InputError("候选数超过 60000。请减少重复网络的备选点或锁定已知通道")
    return Problem(old, new, rules, probes, transform, before, hits, choices, excluded)
