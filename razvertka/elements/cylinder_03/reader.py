"""Recover both end planes, including relative rotation, from live sketch edges."""
from dataclasses import dataclass
import math
from typing import Optional

from razvertka.elements.cylinder_01.reader import TOL, shell_arcs
from razvertka.elements.cylinder_02.geometry import rotate
from razvertka.elements.cylinder_02.reader import check_depth, read_cut, read_profile
from ruled_lap_v24 import WindowsCom, coords, model_objects
from .geometry import DoubleCut, allowance


@dataclass(frozen=True)
class Measurement:
    D: Optional[float]
    H: Optional[float]
    s: Optional[float]
    L: Optional[float]
    A1: Optional[float]
    A2: Optional[float]
    A3: Optional[float]
    B: Optional[float]
    basis: str
    unfolded: bool
    changes: dict
    errors: dict
    shift: Optional[float]

    @property
    def complete(self):
        return not self.errors and None not in (self.D, self.H, self.s, self.L,
                                                 self.A1, self.A2, self.A3, self.B, self.shift)


def read_sections(first, second, stock, radius, thickness):
    upper, a1 = read_cut(first, stock, radius, thickness)
    slopes = [(a, b) for a, b in second
              if abs(a[2]-b[2]) > TOL and math.dist(a[:2], b[:2]) > TOL]
    if len(slopes) != 1:
        raise ValueError("Не определена наклонная сторона нижнего среза.")
    left, right = sorted(slopes[0], key=lambda p: p[2])
    phi = math.atan2(right[1]-left[1], right[0]-left[0])

    def align(p):
        return (*rotate(p[:2], -phi), stock-p[2])

    mirrored = [(align(a), align(b)) for a, b in second]
    lower, a2 = read_cut(mirrored, stock, radius, thickness)
    a3 = math.degrees(phi) % 360.
    # Each contour includes the opposite stock margin. Both margins cancel.
    shift = stock - upper - allowance(thickness, math.tan(math.radians(a1)))
    return upper + lower - stock, a1, a2, 0. if 360.-a3 < 1e-9 else a3, shift


def read_sketches(com, snapshot, base):
    sections = []
    for role in ("slope", "lower"):
        cut = com.query(snapshot.roles[role+"Cut"], "ICutExtrusion")
        check_depth(cut, base.diameter/2 + base.thickness)
        feature = com.query(snapshot.roles[role+"Sketch"], "IFeature7")
        edges = model_objects(com, feature, 7, "IEdge")
        if not all(e.IsSketchEdge and e.IsStraight for e in edges):
            raise ValueError("Проверьте отрезки обоих эскизов срезов.")
        sections.append([(coords(e.GetPoint(True)), coords(e.GetPoint(False))) for e in edges])
    return sections


def measure(snapshot, record):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(("D", "H", "s", "L", "A1", "A2", "A3", "B"))
    errors = {}
    shift = None
    try:
        com = WindowsCom()
        raw = {}
        base = read_profile(shell_arcs(com, snapshot, raw), raw, basis)
        for key in ("D", "s", "L", "B"):
            values[key] = raw[key]
        sections = read_sketches(com, snapshot, base)
        h, a1, a2, a3, shift = read_sections(*sections, raw["H"], base.diameter/2, base.thickness)
        values.update(H=h, A1=a1, A2=a2, A3=a3)
        DoubleCut(base.diameter, h, base.thickness, base.lap, a1, a2, a3, values["B"])
    except Exception as exc:
        reason = str(exc) or "Не удалось определить срезы."
        errors = {key: reason for key, value in values.items() if value is None} or {"model": reason}
    changes = {key: (saved[key], value) for key, value in values.items()
               if value is not None and abs(value-saved[key]) > TOL}
    return Measurement(**values, basis=basis, unfolded=snapshot.unfolded, changes=changes,
                       errors=errors, shift=shift)
