"""Resolve free pads and footprint instances to absolute PCB coordinates."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from .geometry import EPS, Point, box_depth, rotate
from .records import InputError, open_pcb

MM = 0.0254


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e9:
        raise InputError(f"无效的坐标或尺寸 {value!r}")
    return float(value)


def mm(value):
    return MM * number(value)


@dataclass(frozen=True)
class Pad:
    uid: str
    ref: str
    net: str
    at: Point
    side: str
    angle: float
    shape: str
    width: float
    height: float
    corner: float
    mask: float | None
    test: bool
    drilled: bool
    special: bool
    line: int
    hole_mm: float = 0.0
    instance_line: int = 0

    def depth(self, point):
        """Distance inside copper. Ellipses use a safe inscribed circle."""
        x, y = rotate((point[0] - self.at[0], point[1] - self.at[1]), -self.angle)
        a, b = self.width / 2, self.height / 2
        if self.shape == "ELLIPSE":
            return min(a, b) - math.hypot(x, y)
        return box_depth(x, y, a, b, min(a, b) if self.shape == "OVAL" else self.corner)

    def outer_depth(self, point):
        if self.shape == "ELLIPSE" and self.width != self.height:
            return max(self.width, self.height) / 2 - math.dist(point, self.at)
        return self.depth(point)


@dataclass
class Board:
    file: str
    uuid: str
    pads: list[Pad]
    outline: list[Point]
    warnings: list[str]

    def lookup(self, name):
        matches = [pad for pad in self.pads if name in (pad.ref, pad.uid)]
        if len(matches) != 1:
            raise InputError(
                f"{self.file} 中 {name!r} 匹配到 {len(matches)} 个焊盘，请检查编号或使用图元 ID"
            )
        return matches[0]


def _pad(atom, key, *, ref=None, net=None, comp=None, instance_line=0):
    d = atom.data
    layer, angle = d["layerId"], number(d["padAngle"])
    x, y = mm(d["centerX"]), mm(d["centerY"])
    if layer not in (1, 2, 12):
        raise InputError(f"第 {atom.line} 行焊盘层不支持")
    mask = d.get("bottomSolderExpansion" if layer == 2 else "topSolderExpansion")
    if comp is not None:
        if comp["layerId"] not in (1, 2):
            raise InputError("封装层不支持")
        if comp["layerId"] == 2:
            # JLCEDA bottom-side placement reflects local Y before rotation.
            y, angle = -y, -angle
            layer = {1: 2, 2: 1, 12: 12}[layer]
        phi = number(comp["angle"])
        x, y = rotate((x, y), phi)
        x += mm(comp["x"])
        y += mm(comp["y"])
        angle += phi
    land = d["defaultPad"]
    kind = land["padType"]
    if kind not in ("RECT", "ELLIPSE", "OVAL"):
        raise InputError(f"第 {atom.line} 行焊盘形状 {kind} 不支持，拒绝猜测接触范围")
    w, h = mm(land["width"]), mm(land["height"])
    r = mm(land.get("radius", 0))
    if min(w, h) <= 0 or r < 0 or 2 * r > min(w, h) + EPS:
        raise InputError(f"第 {atom.line} 行焊盘尺寸或圆角无效")
    signal = d.get("netName", "") if net is None else net
    if not isinstance(signal, str):
        raise InputError(f"第 {atom.line} 行网络不是文本")
    hole = d.get("hole")
    centered = not d.get("padOffsetX") and not d.get("padOffsetY")
    hole_mm = mm(hole["width"]) if centered and hole and hole.get("holeType") == "ROUND" else 0
    return Pad(
        key,
        str(d["num"]) if ref is None else ref,
        signal,
        (x, y),
        {1: "top", 2: "bottom", 12: "multi"}[layer],
        angle,
        kind,
        w,
        h,
        r,
        None if mask is None else mm(mask),
        d.get("padType") == "TEST",
        hole is not None,
        bool(d.get("specialPad")),
        atom.line,
        hole_mm,
        instance_line,
    )


def _outline(path):
    if len(path) == 7 and path[0] == "R" and path[5:] == [0, 0]:
        x, y, w, h = map(mm, path[1:5])
        return [(x, y), (x + w, y), (x + w, y - h), (x, y - h), (x, y)]
    if "L" in path and all(v == "L" or type(v) in (int, float) for v in path):
        coords = [mm(v) for v in path if v != "L"]
        if len(coords) >= 6 and len(coords) % 2 == 0:
            pts = list(zip(coords[::2], coords[1::2]))
            return pts if pts[0] == pts[-1] else pts + [pts[0]]
    return []


def load_board(path, name=None):
    file, docs, _ = open_pcb(path, name)
    items = [(uid, atoms) for (kind, uid), atoms in docs.items() if kind == "PCB"]
    if len(items) != 1:
        raise InputError(f"{file.name} 需要一个有效 PCB 文档")
    uid, atoms = items[0]
    attrs, nets, pads, outlines, warnings = {}, {}, [], [], []
    for (kind, key), atom in atoms.items():
        d = atom.data
        if kind == "ATTR" and d.get("key") in ("Footprint", "Designator"):
            attr = d["parentId"], d["key"]
            if attr in attrs and attrs[attr] != d["value"]:
                raise InputError(f"属性冲突 {key}")
            attrs[attr] = d["value"]
        if kind == "PAD_NET":
            parts = json.loads(key)
            if not isinstance(parts, list) or len(parts) != 4 or parts[0] != kind:
                raise InputError(f"焊盘映射无效 {key}")
            slot = tuple(str(v) for v in parts[1:])
            if slot in nets and nets[slot] != d["padNet"]:
                raise InputError(f"网络冲突 {key}")
            nets[slot] = d["padNet"]
        if kind == "POLY" and d.get("polyType") == "BOARD_OUTLINE":
            outlines.append(_outline(d["path"]))
        if kind == "PAD":
            pads.append(_pad(atom, key))
    for (kind, key), atom in atoms.items():
        if kind != "COMPONENT":
            continue
        fp = attrs.get((key, "Footprint"))
        ref = attrs.get((key, "Designator")) or key
        footprint = docs.get(("FOOTPRINT", fp))
        if not footprint:
            raise InputError(f"{ref} 缺少内嵌封装 {fp}，停止检查")
        for (tag, local_id), local in footprint.items():
            if tag != "PAD":
                continue
            num = str(local.data["num"])
            mapped = nets.get((key, num, local_id), nets.get((key, num, ""), ""))
            if mapped is None:
                mapped = ""
            pads.append(
                _pad(
                    local,
                    key + local_id,
                    ref=f"{ref}.{num}",
                    net=mapped,
                    comp=atom.data,
                    instance_line=atom.line,
                )
            )
    if not pads or len({p.uid for p in pads}) != len(pads):
        raise InputError(f"{file.name} 未找到焊盘或图元 ID 冲突")
    outline = outlines[0] if len(outlines) == 1 else []
    if not outline:
        warnings.append("未解析单一板框，核对板边与夹具边界。")
    if any(p.shape == "ELLIPSE" and abs(p.width - p.height) > EPS for p in pads):
        warnings.append("非圆椭圆按内切圆估计接触余量，邻近检查使用外接圆。")
    if any(p.special for p in pads):
        warnings.append("特殊分层焊盘不参与选针。")
    return Board(file.name, uid, pads, outline, warnings)
