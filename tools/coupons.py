"""Build a family of original, editable JLCEDA Pro fixture coupons.

This is a geometry test board; the names refer to a lamp test harness.
It is not a power supply or charger design. All dimensions below are mm.
"""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "examples"
CHANNELS = ("VBUS", "VBAT", "GND", "OUT", "RESET", "THRESH", "DISCH", "STATUS")
HOLES = {"H1": (3, 3), "H2": (51, 3), "H3": (3, 29)}
LANDS = [(10 + 10 * (i % 4), 23 if i < 4 else 10) for i in range(8)]
STAMP = 1798102800000  # fixed example metadata for reproducible regeneration


def mil(mm):
    return round(mm / 0.0254, 6)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def save(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def build(name, index, angle=0):
    folder = ROOT / name
    (folder / "pcb").mkdir(parents=True, exist_ok=True)
    board, pcb, client = [f"b1dc{index:04x}{n:08x}" for n in (1, 2, 3)]
    title = f"Lamp-{name}"
    base = dict(
        uuid=pcb,
        title=title,
        board=board,
        source="",
        parent_uuid="",
        version=str(STAMP),
        updateTime=STAMP,
    )
    profile = dict(
        boards={board: dict(uuid=board, title="Coupon", zIndex=1)},
        schematics={},
        sheets={},
        pcbs={pcb: base},
        panels={},
        blockSymbols={},
        simSchematics={},
        simulations={},
    )
    save(
        folder / f"{name}.eprj3",
        dict(
            name=name,
            format="folder",
            profile=profile,
            config=dict(defaultSheet="", settings={}),
            pcb_count=1,
            ticket=1,
            g_ticket=1,
        ),
    )
    lines = []

    def add(kind, value, key=None):
        head = {"type": kind}
        if kind != "DOCHEAD":
            head.update(ticket=len(lines), id=key or f"e{len(lines):015x}")
        lines.append(f"{compact(head)}||{compact(value)}|")

    def xy(x, y):
        # A 90° rotation and change of origin, without mirroring the contact face.
        return (mil(42 - y), mil(7 + x)) if angle else (mil(x), mil(y))

    def prim(layer, **values):
        return dict(groupId=0, locked=False, zIndex=-1, layerId=layer, **values)

    def pad(num, net, x, y, size=1.5, layer=1, shape="ELLIPSE", func="TEST"):
        cx, cy = xy(x, y)
        drilled = layer == 12
        land = dict(padType=shape, width=mil(size), height=mil(size))
        if shape == "RECT":
            land.update(radius=mil(0.12))
        hole = (
            dict(holeType="ROUND", width=mil(2), height=mil(2), cornerRadius=0) if drilled else None
        )
        add(
            "PAD",
            prim(
                layer,
                netName=net,
                num=num,
                centerX=cx,
                centerY=cy,
                padAngle=angle,
                hole=hole,
                defaultPad=land,
                specialPad=[],
                padOffsetX=0,
                padOffsetY=0,
                relativeAngle=0,
                plated=not drilled,
                padType=func,
                topSolderExpansion=mil(0.04),
                bottomSolderExpansion=mil(0.04),
                topPasteExpansion=-4000,
                bottomPasteExpansion=-4000,
                connectMode=None,
                spokeSpace=None,
                spokeWidth=None,
                spokeAngle=None,
                padLen=0,
            ),
        )

    def trace(net, x, y, xx, yy, layer=1):
        a, b = xy(x, y)
        c, d = xy(xx, yy)
        add("LINE", prim(layer, netName=net, startX=a, startY=b, endX=c, endY=d, width=mil(0.25)))

    def label(text, x, y, size=0.82):
        a, b = xy(x, y)
        add(
            "STRING",
            prim(
                3,
                x=a,
                y=b,
                text=text,
                fontFamily="default",
                fontSize=mil(size),
                strokeWidth=mil(0.14),
                bold=0,
                italic=0,
                origin="LEFT_BOTTOM",
                angle=angle,
                reverse=False,
                expansion=0,
                mirror=False,
                specialColor=None,
            ),
        )

    add(
        "DOCHEAD",
        dict(
            docType="PCB",
            client=client,
            uuid=pcb,
            updateTime=STAMP,
            version=str(STAMP),
            editVersion="2.3.0",
            user={},
        ),
    )
    add("META", dict(title=title, parent="", source="", board=board, zIndex=None), "META")
    add(
        "CANVAS",
        dict(
            originX=0,
            originY=0,
            unit="mm",
            gridXSize=5,
            gridYSize=5,
            snapXSize=5,
            snapYSize=5,
            altSnapXSize=1,
            altSnapYSize=1,
            gridType="GRID",
            multiGridType="NONE",
            multiGridRatio=5,
            highlightValue=0.5,
            layerBrightness="NORMAL",
        ),
        "CANVAS",
    )
    for net in ("", *CHANNELS):
        add(
            "NET",
            dict(
                netType=None,
                specialColor=None,
                retLine=True,
                differentialName=None,
                isPositiveNet=False,
                equalLengthGroupName=None,
            ),
            compact(["NET", net]),
        )
    points = [xy(*p) for p in ((0, 0), (54, 0), (54, 32), (0, 32), (0, 0))]
    path = [*points[0], "L", *[v for p in points[1:] for v in p]]
    add("POLY", prim(11, netName="", width=mil(0.1), path=path, polyType="BOARD_OUTLINE"))
    for num, (x, y) in HOLES.items():
        pad(num, "", x, y, 2, 12, func="NORMAL")
    label("PROBE BRIDGE  /  " + name, 7, 28.6, 1.3)
    label("LAMP   08   /   FIXTURE  COUPON", 7, 2.4)
    label("+", 50.4, 28.4, 1.4)
    lands = dict(zip(CHANNELS, LANDS))
    extra = {}
    if name == "eco":
        lands.update(VBAT=(30, 23), GND=(20, 23), RESET=(10.5, 10), THRESH=(24, 10))
        extra.update(RESET=(14, 10), DISCH=(34, 10))
    if name in ("crowded", "blocked"):
        lands["VBAT"] = (11.9, 23)
        extra["VBUS"] = (6.8, 23)
    if name == "blocked":
        del lands["OUT"]
    for i, net in enumerate(CHANNELS, 1):
        if net not in lands:
            continue
        x, y = lands[net]
        small = name == "eco" and net == "DISCH"
        layer = 2 if name == "blocked" and net == "STATUS" else 1
        pad(
            f"T{i}", net, x, y, 0.52 if small else 1.5, layer, "RECT" if net == "OUT" else "ELLIPSE"
        )
        y2 = y - 3.5 if y > 16 else y + 3.5
        pad(f"J{i}", net, x, y2, 0.6, layer, "RECT", "NORMAL")
        trace(net, x, y, x, y2, layer)
        if net in extra:
            xx, yy = extra[net]
            pad(f"B{i}", net, xx, yy, 1.35)
            trace(net, x, y, xx, yy)
        lx = x - 1.6
        if "VBUS" in extra and net in ("VBUS", "VBAT"):
            lx = 6.5 if net == "VBUS" else 11.5
        label(net, lx, y + 1.7 if y > 16 else y - 2.45)
    (folder / "pcb" / f"{title}.epcb2").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    for num, version in enumerate(("base", "rotate", "eco", "crowded", "blocked"), 1):
        build(version, num, 90 if version == "rotate" else 0)
    with (ROOT / "fixture.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["channel", "net", "x_mm", "y_mm", "side", "required", "locked"])
        for i, (net, p) in enumerate(zip(CHANNELS, LANDS), 1):
            writer.writerow([f"P{i:02}", net, *p, "top", 1, 0])
    save(
        ROOT / "rules.json",
        dict(
            anchors=list(HOLES),
            max_residual_mm=0.05,
            tip_diameter_mm=0.4,
            tolerance_mm=0.15,
            pitch_mm=2.54,
            min_drill_mm=1.5,
            keepouts=[],
            allow_rewire=True,
        ),
    )
