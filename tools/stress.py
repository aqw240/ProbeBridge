"""Reproducible adversarial fixture family, generated as real .eprj3 folders.

Each pair has a tempting first choice which blocks the second probe. This is
an algorithm stress test, not a measurement of typical production yield.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from probebridge.board import load_board
from probebridge.config import COLUMNS, Rules, read_fixture
from probebridge.contact import prepare
from probebridge.records import records
from probebridge.solver import solve
from probebridge.verify import verify, write_plan


def write(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def packed(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def mil(mm):
    return round(mm / 0.0254, 6)


def stress_board(folder, pairs, revised):
    sample = ROOT / "examples/base"
    index = json.loads((sample / "base.eprj3").read_text(encoding="utf-8"))
    atoms = list(records(sample / "pcb/Lamp-base.epcb2"))
    templates = {h["type"]: body for _, h, body in atoms}
    tpad = {v["num"]: v for _, h, v in atoms if h["type"] == "PAD"}
    name = "next" if revised else "prev"
    index["name"] = name
    pcb = f"b222{pairs:08x}{int(revised):04x}"
    info = next(iter(index["profile"]["pcbs"].values()))
    index["profile"]["pcbs"] = {pcb: {**info, "title": name, "uuid": pcb}}
    root = folder / name
    (root / "pcb").mkdir(parents=True, exist_ok=True)
    write(root / f"{name}.eprj3", index)
    lines = []

    def add(tag, data, key=None):
        meta = {"type": tag}
        if tag != "DOCHEAD":
            meta.update(ticket=len(lines), id=key or f"b{len(lines):015x}")
        lines.append(f"{packed(meta)}||{packed(data)}|")

    cols = math.ceil(math.sqrt(pairs))
    rows = math.ceil(pairs / cols)
    width, height = cols * 13 + 12, rows * 6 + 12
    add("DOCHEAD", {**templates["DOCHEAD"], "uuid": pcb})
    add("META", {**templates["META"], "title": name}, "META")
    add("CANVAS", templates["CANVAS"], "CANVAS")
    add("POLY", {**templates["POLY"], "path": ["R", 0, mil(height), mil(width), mil(height), 0, 0]})
    for i, (x, y) in enumerate(((3, 3), (width - 3, 3), (3, height - 3)), 1):
        key = f"H{i}"
        add("PAD", {**tpad[key], "centerX": mil(x), "centerY": mil(y)})
    fixture = []
    for i in range(pairs):
        x, y = 11 + i % cols * 13, 9 + i // cols * 6
        for j in (0, 1):
            k = 2 * i + j + 1
            net = f"N{k:04}"
            point = x + j * (1.9 if revised else 4.6)
            add("NET", templates["NET"], packed(["NET", net]))
            add(
                "PAD",
                {
                    **tpad["T1"],
                    "num": f"T{k}",
                    "netName": net,
                    "centerX": mil(point),
                    "centerY": mil(y),
                },
            )
            if revised and not j:
                add(
                    "PAD",
                    {
                        **tpad["T1"],
                        "num": f"B{k}",
                        "netName": net,
                        "centerX": mil(x - 3.2),
                        "centerY": mil(y),
                    },
                )
                add(
                    "LINE",
                    {
                        **templates["LINE"],
                        "layerId": 1,
                        "netName": net,
                        "startX": mil(x - 3.2),
                        "startY": mil(y),
                        "endX": mil(x),
                        "endY": mil(y),
                    },
                )
            fixture.append([f"P{k:04}", net, round(point, 3), y, "top", 1, 0])
    (root / "pcb" / f"{name}.epcb2").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )
    if not revised:
        with (folder / "fixture.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows(fixture)
        shutil.copyfile(sample.parent / "rules.json", folder / "rules.json")


def benchmark(folder, pairs=64, repeat=3):
    for revised in (False, True):
        stress_board(folder, pairs, revised)
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        problem = prepare(
            load_board(folder / "prev"),
            load_board(folder / "next"),
            read_fixture(folder / "fixture.csv"),
            Rules.load(folder / "rules.json"),
        )
        built = time.perf_counter()
        opt = solve(problem)
        solved = time.perf_counter()
        write_plan(folder / "plan.csv", opt)
        check = verify(problem, folder / "plan.csv")
        done = time.perf_counter()
        if (
            not opt.optimal
            or len(opt.greedy) != pairs
            or len(opt.selected) != 2 * pairs
            or not check["complete"]
            or not check["valid"]
        ):
            raise RuntimeError("stress validation failed")
        times.append(
            [1000 * t for t in (built - start, solved - built, done - solved, done - start)]
        )
    result = dict(
        channels=2 * pairs,
        greedy=len(opt.greedy),
        joint=len(opt.selected),
        conflicts=opt.edges,
        components=opt.components,
        verified_pairs=check["pairs"],
        optimal=opt.optimal,
        repeat=repeat,
        python=sys.version.split()[0],
        median_ms=dict(
            zip(
                ["read_and_prepare", "solve", "export_verify", "total"],
                [round(statistics.median(col), 2) for col in zip(*times)],
            )
        ),
    )
    write(folder / "benchmark.json", result)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=64)
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args()
    if not 1 <= args.pairs <= 2048 or not 1 <= args.repeat <= 50:
        ap.error("pairs must be 1..2048, repeat 1..50")
    result = benchmark(ROOT / "build" / f"stress-{args.pairs}", args.pairs, args.repeat)
    print(json.dumps(result, indent=2))
