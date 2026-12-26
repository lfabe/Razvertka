"""Recover roll angle and cutting plane from the live sketches, folded or flat."""
from dataclasses import dataclass
import math
from typing import Optional

from razvertka.elements.cylinder_01.reader import TOL, read_arcs, shell_arcs
from ruled_lap_v24 import WindowsCom, coords, model_objects
from .geometry import Oblique, rotate


@dataclass(frozen=True)
class Measurement:
    D: Optional[float]
    H: Optional[float]
    s: Optional[float]
    L: Optional[float]
    A: Optional[float]
    B: Optional[float]
    basis: str
    unfolded: bool
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and None not in (self.D, self.H, self.s, self.L, self.A, self.B)


def read_profile(arcs, values, basis):
    main = [a for a in arcs if a[2] > math.pi*a[1]]
    if len(main) != 1:
        raise ValueError("Не найдена основная дуга цилиндра.")
    others = [point for a in arcs if a is not main[0] for point in a[3]]
    free = [p for p in main[0][3] if all(math.dist(p, other) > TOL for other in others)]
    if len(free) != 1:
        raise ValueError("Не удалось определить начало шва.")
    b = math.atan2(free[0][1], free[0][0])
    values["B"] = math.degrees(b) % 360
    if abs(values["B"]-360) < 1e-9:
        values["B"] = 0.

    def unroll(point):
        return (*rotate(point[:2], -b), point[2])

    aligned = [(unroll(c), r, length, [unroll(p) for p in ends]) for c, r, length, ends in arcs]
    return read_arcs(aligned, values, basis)


def check_depth(cut, limit):
    if not all(cut.ExtrusionType(side) == 0 and cut.Depth(side) > limit for side in (True, False)):
        raise ValueError("Вырез должен перекрывать весь патрубок в обе стороны от плоскости эскиза.")


def read_cut(lines, stock, radius, thickness, *, remove=False):
    # Independent of the collection order and of the drawing direction.
    points = [point for segment in lines for point in segment]
    if len(points) != 8 or any(abs(y) > TOL for _, y, _ in points):
        raise ValueError("Не подтверждён эскиз среза на плоскости ZX.")
    left, right = min(x for x, _, _ in points), max(x for x, _, _ in points)
    limit = radius + thickness
    if left >= -limit or right <= limit:
        raise ValueError("Срез не охватывает всю ширину обечайки.")
    edge, closing = (max, min) if remove else (min, max)
    zl, zr = (edge(z for x, _, z in points if abs(x-side) <= TOL) for side in (left, right))
    end = closing(z for _, _, z in points)
    outside = end < min(0., zr) if remove else end > max(zl, stock)
    if zl <= zr or not outside:
        raise ValueError("Проверьте угол и границы косого среза.")
    corners = [(left, 0, zl), (right, 0, zr), (right, 0, end), (left, 0, end)]
    check_contour(lines, corners)
    slope = (zl-zr)/(right-left)
    z = zl - (radius-left)*slope
    if z - slope*thickness <= 0:
        raise ValueError("Исходная обечайка не перекрывает плоскость среза.")
    return stock-z, math.degrees(math.atan(slope))


def check_contour(lines, corners):
    remaining = list(lines)
    for a, b in zip(corners, corners[1:] + corners[:1]):
        matches = [line for line in remaining
                   if any(math.dist(x, a) <= TOL and math.dist(y, b) <= TOL
                          for x, y in (line, line[::-1]))]
        if len(matches) != 1:
            raise ValueError("Изменён контур эскиза косого среза.")
        remaining.remove(matches[0])


def measure(snapshot, record):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(("D", "H", "s", "L", "A", "B"))
    errors = {}
    try:
        com = WindowsCom()
        raw = {}
        arcs = shell_arcs(com, snapshot, raw)
        values["s"] = raw["s"]
        base = read_profile(arcs, raw, basis)
        for key in ("D", "L", "B"):
            values[key] = raw[key]
        cut = com.query(snapshot.roles["slopeCut"], "ICutExtrusion")
        check_depth(cut, base.diameter/2 + base.thickness)
        feature = com.query(snapshot.roles["slopeSketch"], "IFeature7")
        edges = model_objects(com, feature, 7, "IEdge")
        if not all(e.IsSketchEdge and e.IsStraight for e in edges):
            raise ValueError("Проверьте отрезки эскиза косого среза.")
        lines = [(coords(e.GetPoint(True)), coords(e.GetPoint(False))) for e in edges]
        values["H"], values["A"] = read_cut(lines, raw["H"], base.diameter/2, base.thickness,
                                           remove=cut.Cut)
        Oblique(base.diameter, values["H"], base.thickness, base.lap, values["A"], values["B"])
    except Exception as exc:
        reason = str(exc) or "Не удалось измерить косой срез."
        errors = {key: reason for key, value in values.items() if value is None} or {"model": reason}
    changes = {key: (saved[key], value) for key, value in values.items()
               if value is not None and abs(value-saved[key]) > TOL}
    return Measurement(**values, basis=basis, unfolded=snapshot.unfolded, changes=changes, errors=errors)
