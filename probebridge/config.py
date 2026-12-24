"""Typed inputs. A missing constraint must not silently become a default."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from .geometry import EPS, Point, box_depth, fit
from .records import InputError

COLUMNS = ("channel", "net", "x_mm", "y_mm", "side", "required", "locked")
SIDES = ("top", "bottom")


def safe_cell(text):
    # Preserve signed supply names while guarding formula-like spreadsheet cells.
    if text.startswith("'") or text.lstrip().startswith(
        ("=", "-", "+", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + text
    return text


def scalar(value, key, lo=0, hi=1e5):
    if type(value) not in (float, int) or not isfinite(value) or not lo <= value <= hi:
        raise InputError(f"{key} 必须为 {lo} 至 {hi} 之间的有限数")
    return float(value)


def flag(row, key):
    if row[key] not in ("0", "1"):
        raise InputError(f"{key} 只能是 0 或 1")
    return row[key] == "1"


def coordinate(value):
    return scalar(float(value), "坐标", -1e6, 1e6)


@dataclass(frozen=True)
class Probe:
    channel: str
    net: str
    at: Point
    side: str
    required: bool
    locked: bool


def read_csv(path, columns=COLUMNS):
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if sorted(reader.fieldnames or []) != sorted(columns):
            raise InputError(f"{Path(path).name} 列应为 {','.join(columns)}")
        for row in reader:
            if None in row or None in row.values():
                raise InputError(f"{Path(path).name}:{reader.line_num} 列数错误")
            yield row


def read_fixture(path):
    probes = []
    seen = set()
    for row in read_csv(path):
        for key in ("channel", "net"):
            text = row[key]
            if text.startswith("'") and safe_cell(text[1:]) == text:
                row[key] = text = text[1:]
            if not text.strip() or text.strip() != text or not text.isprintable():
                raise InputError(f"针表 {key} 不能为空、含控制符或首尾空格")
        ch = row["channel"]
        if ch in seen or row["side"] not in SIDES:
            raise InputError(f"{ch} 通道重复或测试面无效")
        seen.add(ch)
        probes.append(
            Probe(
                ch,
                row["net"],
                (coordinate(row["x_mm"]), coordinate(row["y_mm"])),
                row["side"],
                flag(row, "required"),
                flag(row, "locked"),
            )
        )
    if not probes or not any(p.required for p in probes):
        raise InputError("针表至少要有一个必测通道")
    return probes


@dataclass(frozen=True)
class Zone:
    side: str
    rect: tuple[float, float, float, float]

    def touches(self, side, point, radius):
        if self.side not in (side, "both"):
            return False
        x1, y1, x2, y2 = self.rect
        depth = box_depth(
            point[0] - (x1 + x2) / 2, point[1] - (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
        )
        return depth + radius >= -EPS


@dataclass(frozen=True)
class Rules:
    anchors: tuple[str, ...]
    max_residual_mm: float
    tip_diameter_mm: float
    tolerance_mm: float
    pitch_mm: float
    min_drill_mm: float
    keepouts: tuple[Zone, ...]
    allow_rewire: bool
    extra_pads: tuple[str, ...] = ()
    mask_default_mm: float | None = None
    node_limit: int = 200000

    @property
    def radius(self):
        return self.tip_diameter_mm / 2 + self.tolerance_mm

    def align(self, old, new):
        a, b = {}, {}
        for key in self.anchors:
            p, q = old.lookup(key), new.lookup(key)
            if (
                p.side != q.side
                or p.drilled != q.drilled
                or (
                    p.drilled
                    and (min(p.hole_mm, q.hole_mm) <= 0 or abs(p.hole_mm - q.hole_mm) > EPS)
                )
            ):
                raise InputError(f"定位基准 {key} 的层面、孔型或孔径发生变化")
            a[key], b[key] = p.at, q.at
        return fit(a, b, self.max_residual_mm)

    @classmethod
    def load(cls, path):
        config = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise InputError("规则必须是 JSON 对象")
        unknown = set(config) - set(cls.__dataclass_fields__)
        if unknown:
            raise InputError(f"未识别的规则字段 {sorted(unknown)}")
        anchors = config["anchors"]
        extra = config.get("extra_pads", [])
        for names in (anchors, extra):
            if (
                not isinstance(names, list)
                or not all(isinstance(k, str) and k for k in names)
                or len(set(names)) != len(names)
            ):
                raise InputError("定位和测试点列表必须使用不重复的编号")
        if len(anchors) < 3:
            raise InputError("至少需要三个定位基准")
        zones = []
        for zone in config.get("keepouts", []):
            if set(zone) != {"side", "rect"} or zone["side"] not in (*SIDES, "both"):
                raise InputError("禁入区必须指定 side 与 rect")
            x, y, xx, yy = (scalar(v, "rect", -1e6, 1e6) for v in zone["rect"])
            if x >= xx or y >= yy:
                raise InputError("禁入区须为 [xmin,ymin,xmax,ymax]")
            zones.append(Zone(zone["side"], (x, y, xx, yy)))
        rewire = config.get("allow_rewire", False)
        limit = config.get("node_limit", 200000)
        if type(rewire) is not bool or type(limit) is not int or limit < 1:
            raise InputError("allow_rewire 须用布尔值，node_limit 须用正整数")
        mask = config.get("mask_default_mm")
        if mask is not None:
            mask = scalar(mask, "mask_default_mm", -100, 100)
        rules = cls(
            tuple(anchors),
            scalar(config["max_residual_mm"], "max_residual_mm"),
            scalar(config["tip_diameter_mm"], "tip_diameter_mm", 0.001),
            scalar(config["tolerance_mm"], "tolerance_mm"),
            scalar(config["pitch_mm"], "pitch_mm", 0.001),
            scalar(config["min_drill_mm"], "min_drill_mm", 0.001),
            tuple(zones),
            rewire,
            tuple(extra),
            mask,
            limit,
        )
        if rules.pitch_mm < max(rules.tip_diameter_mm, rules.min_drill_mm):
            raise InputError("针距不能小于针尖直径或最小孔距")
        return rules
