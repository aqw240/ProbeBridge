"""Read the actual pin table back and check it without trusting solver decisions."""

from __future__ import annotations

import csv
from dataclasses import asdict
from math import dist
from pathlib import Path

from .config import coordinate, read_csv, safe_cell
from .contact import WHY, Problem, Surface
from .geometry import EPS
from .records import InputError
from .solver import Solution

FIELDS = (
    "channel",
    "net",
    "side",
    "action",
    "old_socket",
    "x_mm",
    "y_mm",
    "pcb_x_mm",
    "pcb_y_mm",
    "pad_id",
    "pad_ref",
    "margin_mm",
)
TEXT_KEYS = {"channel", "net", "old_socket", "pad_id", "pad_ref"}


def write_plan(path, solution: Solution):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for opt in solution.selected.values():
            writer.writerow(
                dict(
                    channel=safe_cell(opt.channel),
                    net=safe_cell(opt.net),
                    side=opt.side,
                    action=opt.action,
                    old_socket=safe_cell(opt.source),
                    x_mm=f"{opt.at[0]:.9f}",
                    y_mm=f"{opt.at[1]:.9f}",
                    pcb_x_mm=f"{opt.target[0]:.9f}",
                    pcb_y_mm=f"{opt.target[1]:.9f}",
                    pad_id=safe_cell(opt.pad),
                    pad_ref=safe_cell(opt.ref),
                    margin_mm=f"{opt.margin:.9f}",
                )
            )


def verify(problem: Problem, path):
    """Recompute geometry, net and socket semantics; independently check all pairs."""
    probes = {p.channel: p for p in problem.probes}
    t, rules = problem.transform, problem.rules
    surface = Surface(problem.new, rules, t.residual)
    errors, active, pads, sockets = [], {}, set(), set()
    min_pitch = None
    min_margin = None
    checked_pairs = 0
    for row in read_csv(path, FIELDS):
        for key in TEXT_KEYS:
            if row[key].startswith("'") and safe_cell(row[key][1:]) == row[key]:
                row[key] = row[key][1:]
        ch, action, source = row["channel"], row["action"], row["old_socket"]
        if ch not in probes or ch in active:
            raise InputError(f"针表含未知或重复通道 {ch}")
        p = probes[ch]
        at = (coordinate(row["x_mm"]), coordinate(row["y_mm"]))
        new_at = (coordinate(row["pcb_x_mm"]), coordinate(row["pcb_y_mm"]))
        margin = coordinate(row["margin_mm"])
        if (row["net"], row["side"]) != (p.net, p.side):
            errors.append(f"{ch} 网络或面与需求不符")
        if dist(t.forward(at), new_at) > EPS:
            errors.append(f"{ch} 夹具坐标与新版 PCB 坐标不一致")
        if p.locked and action != "KEEP":
            errors.append(f"{ch} 不可移动")
        if action == "DRILL":
            if source or any(abs(x - round(x, 3)) > EPS for x in at):
                errors.append(f"{ch} 新孔应使用 0.001 mm 网格且不占用旧孔")
            if any(
                q.side == p.side and dist(q.at, at) < rules.min_drill_mm - EPS
                for q in probes.values()
            ):
                errors.append(f"{ch} 新孔过于靠近原孔")
        elif action in ("KEEP", "REWIRE"):
            if source not in probes or source in sockets:
                errors.append(f"{ch} 原孔不存在或重复使用")
            else:
                q = probes[source]
                if q.side != p.side or dist(q.at, at) > EPS:
                    errors.append(f"{ch} 与原孔坐标或层面不一致")
                if action == "KEEP" and source != ch:
                    errors.append(f"{ch} 保留针的孔号发生变化")
                if action == "REWIRE" and (source == ch or q.locked or not rules.allow_rewire):
                    errors.append(f"{ch} 不允许这次换线")
                sockets.add(source)
        else:
            errors.append(f"{ch} 未知动作")
        hit = surface.evaluate(t.forward(at), p.side, p.net, at)
        if hit.code != "OK":
            errors.append(f"{ch} {WHY[hit.code]}")
        if (hit.pad, hit.ref) != (row["pad_id"], row["pad_ref"]):
            errors.append(f"{ch} 无法复现目标焊盘")
        if hit.margin is None or abs(hit.margin - margin) > EPS:
            errors.append(f"{ch} 接触余量不一致")
        if hit.pad in pads:
            errors.append(f"{ch} 重复使用焊盘")
        pads.add(hit.pad)
        for other, pos in active.items():
            if p.side == probes[other].side:
                checked_pairs += 1
                gap = dist(at, pos)
                min_pitch = gap if min_pitch is None else min(gap, min_pitch)
                if gap < rules.pitch_mm - EPS:
                    errors.append(f"{ch} 与 {other} 针距不足")
        active[ch] = at
        min_margin = margin if min_margin is None else min(min_margin, margin)
    missing = sorted(
        ch for ch, p in probes.items() if (p.required or p.locked) and ch not in active
    )
    return dict(
        valid=not errors,
        complete=not missing,
        errors=errors,
        missing=missing,
        retire=sorted(set(probes) - sockets),
        min_pitch_mm=min_pitch,
        min_margin_mm=min_margin,
        pairs=checked_pairs,
        checked=len(active),
    )


def audit_data(problem: Problem, solution: Solution, check):
    """Single report model shared by the browser, CI JSON and fixture drawing."""
    s = solution
    rows = []
    required = greedy_required = covered = 0
    for p in problem.probes:
        k = p.channel
        mandatory = p.required or p.locked
        required += int(mandatory)
        covered += int(mandatory and k in s.selected)
        greedy_required += int(mandatory and k in s.greedy)
        rows.append(
            dict(
                probe=asdict(p),
                original=asdict(problem.before[k]),
                hit=asdict(problem.hits[k]),
                projected=problem.transform.forward(p.at),
                selected=asdict(s.selected[k]) if k in s.selected else None,
                alternatives=[asdict(x) for x in problem.choices[k]],
                rejected=problem.excluded[k],
                conflicts=s.conflicts.get(k, []),
                reasons=s.unresolved.get(k, []),
            )
        )
    status = (
        "BLOCKED"
        if not check["valid"] or not check["complete"]
        else "REVIEW"
        if not s.optimal
        else "REUSE"
        if all(k in s.selected and s.selected[k].action == "KEEP" for k in problem.choices)
        else "MODIFY"
    )
    return dict(
        schema=1,
        status=status,
        old=asdict(problem.old),
        new=asdict(problem.new),
        rules=asdict(problem.rules),
        transform=asdict(problem.transform),
        channels=rows,
        verification=check,
        messages=WHY,
        solver=dict(
            covered=covered,
            required=required,
            greedy_required=greedy_required,
            upper_required=s.upper_required,
            optimal=s.optimal,
            score=s.score,
            nodes=s.nodes,
            components=s.components,
            edges=s.edges,
            candidates=sum(map(len, problem.choices.values())),
        ),
    )
