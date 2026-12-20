"""Recover axis inclination and end planes from the profile plane and live edges."""
from dataclasses import dataclass
import math
from typing import Optional

from razvertka.elements.cylinder_01.reader import TOL, shell_arcs
from razvertka.elements.cylinder_02.reader import check_contour, check_depth, read_profile
from ruled_lap_v24 import WindowsCom, coords, model_objects
from .geometry import Inclined, allowance, local_point


def tolerance(key):
    return 1e-8 if key in ("A", "B", "C1", "C2") else TOL


@dataclass(frozen=True)
class Measurement:
    D: Optional[float]
    H: Optional[float]
    s: Optional[float]
    L: Optional[float]
    A: Optional[float]
    C1: Optional[float]
    C2: Optional[float]
    B: Optional[float]
    basis: str
    unfolded: bool
    changes: dict
    errors: dict
    shift: Optional[float]
    stock: Optional[float]
    surplus: Optional[float]
    cut_extents: tuple

    @property
    def complete(self):
        return not self.errors and None not in (self.D, self.H, self.s, self.L,
                                                 self.A, self.C1, self.C2, self.B, self.shift,
                                                 self.stock, self.surplus)


def read_sections(base, top, stock, limit, inclination):
    """Intersect the measured global ZX lines with the axis, in stock coordinates."""
    a = math.radians(inclination)
    sine, cosine = math.sin(a), math.cos(a)

    def section(lines, upper):
        points = [pt for edge in lines for pt in edge]
        if len(points) != 8 or any(abs(pt[1]) > TOL for pt in points):
            raise ValueError("Проверьте отрезки среза в плоскости ZX.")
        left, right = min(pt[0] for pt in points), max(pt[0] for pt in points)
        if left >= -limit*sine or right <= stock*cosine+limit*sine:
            raise ValueError("Срез не охватывает ширину наклонной обечайки.")
        rim, border = (max, min) if upper else (min, max)
        zl, zr = (rim(z for x, _, z in points if abs(x-side) <= TOL) for side in (left, right))
        end = border(z for _, _, z in points)
        if (end >= min(zl, zr, -limit*cosine) if upper else
                end <= max(zl, zr, stock*sine+limit*cosine)):
            raise ValueError("Проверьте внешние границы эскиза среза.")
        check_contour(lines, [(left, 0, zl), (right, 0, zr), (right, 0, end), (left, 0, end)])
        slope = (zr-zl)/(right-left)
        angle = math.degrees(math.atan(-slope if upper else slope))
        if abs(angle) < 1e-9:
            angle = 0.
        if angle < 0 or (not upper and angle >= inclination):
            raise ValueError("Проверьте направление среза относительно оси.")
        axis = (zl-slope*left)/(sine-slope*cosine)
        along = abs((cosine+slope*sine)/(sine-slope*cosine))
        if (stock-axis if upper else axis) <= limit*along:
            raise ValueError("Обечайка не перекрывает плоскость среза.")
        return axis, angle, along

    bottom, c2, lower = section(base, False)
    upper, c1, _ = section(top, True)
    return (upper-bottom)*sine, c1, c2, bottom-allowance(limit, lower)


def measure(snapshot, record):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(("D", "H", "s", "L", "A", "C1", "C2", "B"))
    errors = {}
    shift = surplus = None
    raw = {}
    extents = []
    try:
        com = WindowsCom()
        plane = com.query(snapshot.roles["axisPlane"], "IPlane3DByAngle")
        if not plane.Direction or not 0 <= plane.Angle < 90:
            raise ValueError("Проверьте направление наклона оси цилиндра.")
        a = values["A"] = 90.-plane.Angle
        arcs = [(local_point(a, *c), r, length, [local_point(a, *pt) for pt in ends])
                for c, r, length, ends in shell_arcs(com, snapshot, raw)]
        base = read_profile(arcs, raw, basis)
        for key in ("D", "s", "L", "B"):
            values[key] = raw[key]
        sections = []
        for role in ("base", "top"):
            cut = com.query(snapshot.roles[role+"Cut"], "ICutExtrusion")
            check_depth(cut, base.diameter/2 + base.thickness)
            feature = com.query(snapshot.roles[role+"Sketch"], "IFeature7")
            edges = model_objects(com, feature, 7, "IEdge")
            if not all(e.IsSketchEdge and e.IsStraight for e in edges):
                raise ValueError("Проверьте отрезки обоих эскизов срезов.")
            lines = [(coords(e.GetPoint(True)), coords(e.GetPoint(False))) for e in edges]
            sections.append(lines)
            # Compare the construction margins too. Sorting each projection
            # separately ignores edge order, direction and roundoff at corners.
            extents.extend(cut.Depth(side) for side in (True, False))
            for axis in (0, 2):
                extents.extend(sorted(pt[axis] for line in lines for pt in line))
        h, c1, c2, shift = read_sections(*sections, raw["H"], base.diameter/2 + base.thickness, a)
        values.update(H=h, C1=c1, C2=c2)
        nominal = Inclined(base.diameter, h, base.thickness, base.lap, a, c1, c2, values["B"], shift)
        surplus = raw["H"]-nominal.stock
    except Exception as exc:
        reason = str(exc) or "Не удалось определить срезы."
        errors = {key: reason for key, value in values.items() if value is None} or {"model": reason}
    changes = {key: (saved[key], value) for key, value in values.items()
               if value is not None and abs(value-saved[key]) > tolerance(key)}
    return Measurement(**values, basis=basis, unfolded=snapshot.unfolded, changes=changes,
                       errors=errors, shift=shift, stock=raw.get("H"), surplus=surplus,
                       cut_extents=tuple(extents))
