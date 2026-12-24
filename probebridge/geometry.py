"""Rigid registration, clearance and deterministic 2-D spatial hashing (mm)."""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, dist, floor, hypot, radians, sin

from .records import InputError

Point = tuple[float, float]
EPS = 1e-7


def rotate(p: Point, angle: float) -> Point:
    r = radians(angle)
    c, s = cos(r), sin(r)
    return p[0] * c - p[1] * s, p[0] * s + p[1] * c


def box_depth(x, y, half_w, half_h, corner=0.0):
    """Signed Euclidean distance to a rounded rectangle. Positive inside."""
    dx = abs(x) - half_w + corner
    dy = abs(y) - half_h + corner
    return corner - min(max(dx, dy), 0) - hypot(max(dx, 0), max(dy, 0))


@dataclass(frozen=True)
class Alignment:
    angle: float
    tx: float
    ty: float
    residual: float
    errors: dict[str, float]

    def forward(self, p: Point) -> Point:
        x, y = rotate(p, self.angle)
        return x + self.tx, y + self.ty

    def inverse(self, p: Point) -> Point:
        return rotate((p[0] - self.tx, p[1] - self.ty), -self.angle)


def fit(before: dict[str, Point], after: dict[str, Point], limit: float) -> Alignment:
    """Least squares SE(2), no scaling/reflection. Require a check off the baseline."""
    if len(before) < 3 or before.keys() != after.keys():
        raise InputError("需至少三对同名、非共线的定位基准")
    n = len(before)

    def centered(points):
        cx, cy = (sum(axis) / n for axis in zip(*points.values()))
        coords = [(points[k][0] - cx, points[k][1] - cy) for k in before]
        xx = sum(x * x for x, _ in coords)
        xy = sum(x * y for x, y in coords)
        yy = sum(y * y for _, y in coords)
        if xx + yy < EPS or xx * yy - xy * xy <= 1e-6 * (xx + yy) ** 2:
            raise InputError("定位基准共线或过于集中，无法排除镜像")
        return (cx, cy), coords

    a, src = centered(before)
    b, dst = centered(after)
    dot = sum(x * u + y * v for (x, y), (u, v) in zip(src, dst))
    cross = sum(x * v - y * u for (x, y), (u, v) in zip(src, dst))
    pairs = [(x, y, u, v) for (x, y), (u, v) in zip(src, dst)]
    if sum(x * u for x, y, u, v in pairs) * sum(y * v for x, y, u, v in pairs) <= sum(
        x * v for x, y, u, v in pairs
    ) * sum(y * u for x, y, u, v in pairs):
        raise InputError("检测到镜像或基准对应错误，停止计算")
    angle = degrees(atan2(cross, dot))
    ax, ay = rotate(a, angle)
    tx, ty = b[0] - ax, b[1] - ay
    errors = {k: dist(rotate(p, angle), q) for k, p, q in zip(before, src, dst)}
    residual = max(errors.values())
    if residual > limit + EPS:
        raise InputError(f"定位残差 {residual:.4f} mm 超出限制 {limit:.4f} mm")
    return Alignment(angle, tx, ty, residual, errors)


class Grid:
    """Index points. Callers still apply the exact distance predicate."""

    def __init__(self, pitch):
        self.pitch = pitch
        self.cells = {}

    def key(self, p):
        return floor(p[0] / self.pitch), floor(p[1] / self.pitch)

    def add(self, p, value):
        self.cells.setdefault(self.key(p), []).append(value)

    def near(self, p, radius):
        x0, y0 = self.key((p[0] - radius, p[1] - radius))
        x1, y1 = self.key((p[0] + radius, p[1] + radius))
        for i in range(x0, x1 + 1):
            for j in range(y0, y1 + 1):
                yield from self.cells.get((i, j), ())
