"""Read a straight pipe from the live profile, including in the unfolded state."""
from dataclasses import dataclass
import math
from typing import Optional

from ruled_lap_v24 import WindowsCom, coords, model_objects
from .geometry import CylinderGeometry


TOL = .001


@dataclass(frozen=True)
class Measurement:
    D: Optional[float]
    H: Optional[float]
    s: Optional[float]
    L: Optional[float]
    basis: str
    unfolded: bool
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and None not in (self.D, self.H, self.s, self.L)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read_arcs(arcs, values, basis):
    # Each arc is (centre, radius, length, end points). Do not depend on COM order.
    concentric = [a for a in arcs if math.hypot(*a[0]) <= TOL]
    main = [a for a in concentric if a[2] > math.pi * a[1]]
    _require(len(main) == 1, "Не подтверждён наружный радиус цилиндра.")
    radius = main[0][1]
    values["D"] = 2 * (radius - (values["s"] if basis == "inner" else 0))
    lips = [a for a in concentric if abs(a[1] - radius - values["s"]) <= TOL and a[2] < math.pi*a[1]]
    _require(len(lips) == 1, "Не подтверждена дуга нахлёста.")
    lip = lips[0]
    # The sketch is the outer surface. L belongs to the contact surface.
    lap = lip[2] * radius / lip[1]
    p = CylinderGeometry(2*radius, values["H"], values["s"], lap)
    remaining = list(arcs)
    for spec in p.profile():
        ends = [(*spec[key], 0.) for key in ("start", "end")]
        matches = [a for a in remaining
                   if math.dist(a[0], (*spec["center"], 0.)) <= TOL
                   and abs(a[1] - spec["radius"]) <= TOL
                   and abs(a[2] - spec["radius"] * math.radians(spec["sweep_deg"])) <= TOL
                   and any(all(math.dist(x, y) <= TOL for x, y in zip(order, ends))
                           for order in (a[3], a[3][::-1]))]
        _require(len(matches) == 1, "Профиль или переход у шва изменён. Проверьте четыре дуги.")
        remaining.remove(matches[0])
    _require(not remaining, "Лишние дуги профиля.")
    values["L"] = lap
    return p


def shell_arcs(com, snapshot, values):
    body = com.query(snapshot.roles["shell"], "ISheetMetalBody")
    ruled = com.query(body, "ISheetMetalRuledShell")
    _require(body.Direction == 0 and body.ThicknessDirection and
             abs(ruled.DraftValue(True)) < 1e-9 and not ruled.UseSegmentation,
             "Проверьте направление и нулевой уклон обечайки.")
    _require(body.UnfoldType == 0 and abs(body.BendCoefficient - .5) < 1e-9,
             "Требуется коэффициент нейтрального слоя 0,50.")
    values["H"] = body.Depth(True)
    values["s"] = body.Thickness
    profile = com.query(snapshot.roles["profile"], "IFeature7")
    edges = model_objects(com, profile, 7, "IEdge")
    _require(len(edges) == 4 and all(e.IsSketchEdge and e.IsArc for e in edges),
             "Не подтверждены четыре дуги профиля.")
    return [(coords(e.MathCurve.GetCentre()), e.MathCurve.Radius, e.GetLength(1),
             [coords(e.GetPoint(side)) for side in (True, False)]) for e in edges]


def measure(snapshot, record):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(("D", "H", "s", "L"))
    errors = {}
    try:
        com = WindowsCom()
        arcs = shell_arcs(com, snapshot, values)
        read_arcs(arcs, values, basis)
    except Exception as exc:
        reason = str(exc) or "Не удалось прочитать цилиндр."
        errors = {key: reason for key, value in values.items() if value is None} or {"model": reason}
    changes = {key: (saved[key], value) for key, value in values.items()
               if value is not None and abs(value - saved[key]) > TOL}
    return Measurement(**values, basis=basis, unfolded=snapshot.unfolded, changes=changes, errors=errors)
