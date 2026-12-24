"""Local, script-isolated HTML report and true-scale fixture overlay."""

from __future__ import annotations

import html
import json
from pathlib import Path

from . import __version__
from .geometry import Alignment


def render_report(data):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    template = template.replace(
        "@@SCRIPT@@", Path(__file__).with_name("report.js").read_text(encoding="utf-8")
    )
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # No board value may terminate the data element or reach an HTML sink.
    body = body.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return template.replace("@@VERSION@@", __version__).replace("@@DATA@@", body)


def overlay(data, side):
    """Coordinates are fixture mm, looking down from the PCB top on either face."""
    t = Alignment(**data["transform"])
    pts = [t.inverse(p) for p in data["new"]["outline"]]
    rows = [r for r in data["channels"] if r["probe"]["side"] == side]
    points = (
        pts
        + [r["probe"]["at"] for r in rows]
        + [r["selected"]["at"] for r in rows if r["selected"]]
    )
    x, y = zip(*points)
    left, top = min(x) - 5, max(y) + 12
    w, h = max(max(x) - left + 5, 76), top - min(y) + 12
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
        f'viewBox="0 0 {w} {h}" font-family="monospace" font-size="1.75">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="3" y="4">PROBEBRIDGE / {side.upper()} / TOP VIEW / {data["status"]}</text>',
        '<text x="3" y="7.5">CHECK ONLY • PRINT 100% • NOT DRILL DATA</text>',
    ]
    if pts:
        coords = " ".join(f"{a - left:.6f},{top - b:.6f}" for a, b in pts)
        out.append(f'<polyline points="{coords}" fill="none" stroke="#334155" stroke-width=".16"/>')
    for key in data["rules"]["anchors"]:
        anchor = next(p for p in data["old"]["pads"] if key in (p["uid"], p["ref"]))
        a, b = anchor["at"]
        X, Y = a - left, top - b
        out.append(
            f'<circle cx="{X}" cy="{Y}" r="{anchor["hole_mm"] / 2 or 0.65}" '
            'fill="none" stroke="#64748b" stroke-width=".12"/>'
        )
        out.append(f'<path d="M{X - 1} {Y}h2 M{X} {Y - 1}v2" stroke="#64748b" stroke-width=".1"/>')
    for row in rows:
        p, choice = row["probe"], row["selected"]
        if p["channel"] in data["verification"]["retire"]:
            a, b = p["at"]
            out.append(
                f'<path d="M{a - left - 0.5} {top - b - 0.5}l1 1 m-1 0l1 -1" stroke="#bf3745" stroke-width=".15"/>'
            )
        if choice:
            a, b = choice["at"]
            X, Y = a - left, top - b
            color = {"KEEP": "#126f63", "REWIRE": "#b05212", "DRILL": "#3252c9"}[choice["action"]]
            text = html.escape(p["channel"])
            out.append(
                f'<g stroke="{color}" fill="none" stroke-width=".12">'
                f'<circle cx="{X}" cy="{Y}" r="{data["rules"]["tip_diameter_mm"] / 2}"/>'
                f'<path d="M{X - 0.7} {Y}h1.4 M{X} {Y - 0.7}v1.4"/>'
                f"<title>{text}</title></g>"
            )
    out.extend(
        [
            f'<path d="M4 {h - 5}v-2m0 1h10m0 -1v2" stroke="black" stroke-width=".15"/>',
            f'<text x="16" y="{h - 5.3}">10 mm   + probe   × remove</text>',
            "</svg>",
        ]
    )
    return "\n".join(out)
