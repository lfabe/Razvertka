"""Measure the two straight halves of a single cut in the live ZX sketch."""
from dataclasses import dataclass
import math
from typing import Optional

from razvertka.elements.cylinder_01.reader import TOL, shell_arcs
from razvertka.elements.cylinder_02.reader import check_contour, check_depth, read_profile
from ruled_lap_v24 import WindowsCom, coords, model_objects
from .geometry import Ridge


@dataclass(frozen=True)
class Measurement:
    D: Optional[float]
    H: Optional[float]
    s: Optional[float]
    L: Optional[float]
    C1: Optional[float]
    C2: Optional[float]
    B: Optional[float]
    basis: str
    unfolded: bool
    changes: dict
    errors: dict
    margin: Optional[float]

    @property
    def complete(self):
        return not self.errors and None not in (self.D, self.H, self.s, self.L, self.C1,
                                                 self.C2, self.B, self.margin)


def read_ridge(lines, stock, limit):
    points = [pt for segment in lines for pt in segment]
    if len(points) != 10 or any(abs(y) > TOL for _, y, _ in points):
        raise ValueError("Ожидается замкнутый контур из пяти отрезков в плоскости эскиза срезов.")
    left = min(x for x, _, _ in points)
    right = max(x for x, _, _ in points)
    if left >= -limit or right <= limit:
        raise ValueError("Срезы не охватывают всю ширину обечайки.")
    centers = [z for x, _, z in points if abs(x) <= TOL]
    if len(centers) != 2:
        raise ValueError("Линия стыка срезов должна проходить через ось патрубка.")
    margin = min(centers)
    zl, zr = (min(z for x, _, z in points if abs(x-side) <= TOL) for side in (left, right))
    end = max(z for _, _, z in points)
    if min(zl, zr) < margin-TOL or end <= max(zl, zr, stock) or margin <= TOL:
        raise ValueError("Проверьте направление и границы левого и правого срезов.")
    check_contour(lines, [(left, 0, zl), (0, 0, margin), (right, 0, zr),
                          (right, 0, end), (left, 0, end)])

    def angle(z, width):
        return 0. if abs(z-margin) <= TOL else math.degrees(math.atan2(z-margin, width))

    return stock-margin, angle(zl, -left), angle(zr, right), margin


def measure(snapshot, record):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(("D", "H", "s", "L", "C1", "C2", "B"))
    errors = {}
    margin = None
    try:
        com = WindowsCom()
        raw = {}
        base = read_profile(shell_arcs(com, snapshot, raw), raw, basis)
        for key in ("D", "s", "L", "B"):
            values[key] = raw[key]
        limit = base.diameter/2 + base.thickness
        check_depth(com.query(snapshot.roles["ridgeCut"], "ICutExtrusion"), limit)
        feature = com.query(snapshot.roles["ridgeSketch"], "IFeature7")
        edges = model_objects(com, feature, 7, "IEdge")
        if not all(e.IsSketchEdge and e.IsStraight for e in edges):
            raise ValueError("Проверьте отрезки левого и правого срезов.")
        lines = [(coords(e.GetPoint(True)), coords(e.GetPoint(False))) for e in edges]
        h, c1, c2, margin = read_ridge(lines, raw["H"], limit)
        values.update(H=h, C1=c1, C2=c2)
        Ridge(base.diameter, h, base.thickness, base.lap, c1, c2, values["B"], margin)
    except Exception as exc:
        reason = str(exc) or "Не удалось измерить срезы."
        errors = {key: reason for key, value in values.items() if value is None} or {"model": reason}
    changes = {key: (saved[key], value) for key, value in values.items()
               if value is not None and abs(value-saved[key]) > TOL}
    return Measurement(**values, basis=basis, unfolded=snapshot.unfolded, changes=changes,
                       errors=errors, margin=margin)
