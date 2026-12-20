"""Read a tilted plane and verify the seam up to its intersection with the cut."""
from dataclasses import dataclass, replace
import math

from geometry import Parameters
from ruled_lap_v24 import WindowsCom, checked, coords, model_objects
from ..cone_02.contact import check_basis, check_transition, contact_edge
from ..cone_02.reader import _body_parameters, _read_shell, _folded
from ..cylinder_02.reader import check_depth
from .geometry import ObliqueCone, read_plane
from .adapter import Cone3, tolerance


@dataclass(frozen=True)
class Measurement:
    D: float
    H1: float
    H2: float
    A: float
    B: float
    s: float
    L: float
    basis: str
    unfolded: bool
    stock: float
    fingerprint: tuple
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and self.stock is not None and all(
            getattr(self, k) is not None for k in Cone3.dimensions)


def check_width(samples, p):
    if (not samples or abs(samples[0][0]) > .001 or abs(samples[-1][0]-p.end(1)[2]) > .001
            or any(abs(w-p.lap) > .001 for _, w in samples)):
        raise ValueError("Не подтверждена ширина нахлёста до косого среза.")
    return p.lap


def _surfaces(snapshot):
    com = WindowsCom()
    root = com.query(snapshot.roles["shell"].Part, "IFeature7")

    def read(shell):
        return contact_edge(com, root, snapshot.roles["cut"].Reference, shell)
    return read


def check_contact(cones, p):
    # Both surfaces contain the full contact strip from the base to the plane.
    pair = sorted(cones, key=lambda f: f.GetDistanceToPoint(*p.contact(.5, 0.)))[:2]
    checked(len(pair) == 2, "Контактные грани")
    for i in range(41):
        fraction = i/40
        end = p.end(fraction)[2]
        for z in (0., end/2, end):
            point = p.contact(fraction, z)
            checked(all(0 <= f.GetDistanceToPoint(*point) <= .001 for f in pair),
                    "Контакт нахлёста у косого среза")


def measure(doc, snapshot, record):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(Cone3.dimensions)
    errors, fingerprint, stock = {}, (), None
    try:
        com = WindowsCom()
        q = com.query
        roles = snapshot.roles
        shell = _read_shell(snapshot, *_body_parameters(snapshot, {}))
        stock = shell.height
        check_basis(shell, q(roles["shell"], "ISheetMetalBody"))
        values.update(D=shell.dimensions(basis)[0], A=shell.draft*2, s=shell.thickness)
        cut = q(roles["sectionCut"], "ICutExtrusion")
        check_depth(cut, shell.radius+shell.thickness*math.hypot(1, shell.slope))
        edges = model_objects(com, q(roles["sectionSketch"], "IFeature7"), 7, "IEdge")
        checked(all(e.IsSketchEdge and e.IsStraight for e in edges), "Эскиз среза конуса")
        lines = [(coords(e.GetPoint(True)), coords(e.GetPoint(False))) for e in edges]
        fingerprint = (tuple(sorted(tuple(round(x, 7) for x in pt) for line in lines for pt in line)),
                       cut.Depth(True), cut.Depth(False))
        with _folded(doc, snapshot, record, _surfaces) as read:
            points, cones = read(shell)
            width = (min(w for _, w in points)+max(w for _, w in points))/2
            if abs(width-saved["L"]) <= .001:
                width = saved["L"]
            body = Parameters.for_cone(2*shell.radius, 2*shell.radius_at(stock), stock,
                                       shell.thickness, width)
            low, high, seam = read_plane(lines, body)
            values.update(H1=low, H2=high, B=seam)
            cone = ObliqueCone(body.bottom, low, high, 2*shell.draft, seam, shell.thickness, width)
            cone = replace(cone, extra=stock-cone.stock)
            check_transition(com, roles["profile"], body)
            values["L"] = check_width(points, cone)
            check_contact(cones, cone)
    except Exception as exc:
        errors["model"] = str(exc) or "Не удалось измерить конический патрубок."
    changes = {k: (saved[k], v) for k, v in values.items()
               if v is not None and abs(v-saved[k]) > tolerance(k)}
    for key, v in values.items():
        if v is not None and key not in changes:
            values[key] = saved[key]
    return Measurement(**values, basis=basis, stock=stock, fingerprint=fingerprint,
                       unfolded=snapshot.unfolded, changes=changes, errors=errors)
