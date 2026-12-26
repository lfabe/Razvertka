"""Recover both end planes and inspect the rolled and developed sheet."""
from dataclasses import dataclass, replace
import math

import ruled_lap_v24 as cad
from ..cone_02.contact import check_basis, check_transition, contact_edge
from ..cone_02.reader import _folded
from ..cone_03.adapter import tolerance
from ..cone_03.reader import cut_curves, sketch_state
from ..cylinder_02.reader import check_depth
from .adapter import Cone6
from .geometry import read_planes


@dataclass(frozen=True)
class Measurement:
    D: float
    d: float
    H: float
    E: float
    F: float
    B: float
    s: float
    L: float
    basis: str
    unfolded: bool
    stock: float
    shift: float
    fingerprint: tuple
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and self.stock is not None and all(
            getattr(self, k) is not None for k in Cone6.dimensions)


def check_width(points, p):
    if (not points or abs(points[0][0]-p.boundary(False, 1.)[2]) > .001
            or abs(points[-1][0]-p.boundary(True, 1.)[2]) > .001
            or not all(math.isfinite(z) and abs(w-p.lap) <= .001 for z, w in points)):
        raise ValueError("Кромка нахлёста должна идти от нижнего до верхнего среза с постоянной шириной.")
    return p.lap


def check_contact(com, cones, p, cut):
    mid = sum(p.boundary(end, .5)[2] for end in (False, True))/2
    pt = p.contact(.5, mid)
    pair = sorted(cones, key=lambda face: face.GetDistanceToPoint(*pt))[:2]
    cad.checked(len(pair) == 2, "Пара контактных граней")
    for end in (False, True):
        rims = [tuple(cut_curves(com, face, cut[end])) for face in pair]
        for i in range(41):
            point = p.boundary(end, i/40)
            cad.checked(all(any(0 <= c.GetDistanceToPoint(*point) <= .001 for c in curves)
                            for curves in rims), "Контакт обеих кромок у торца")
    for fraction in (.01, .5, .99):
        lo, hi = (p.boundary(end, fraction)[2] for end in (False, True))
        for i in range(1, 42):
            point = p.contact(fraction, lo+(hi-lo)*i/42)
            cad.checked(all(0 <= f.GetDistanceToPoint(*point) <= .001 for f in pair),
                        "Контакт между торцами")


def check_flat(com, root, p, cut):
    shell = p.shell
    cad.check_flat(com, root, 4, shell)
    mid = sum(p.boundary(end, 0.)[2] for end in (False, True))/2
    outer = []
    for f in cad.model_objects(com, root, 6, "IFace"):
        if f.IsPlanar:
            x, _, z = cad.coords(f.GetNormal(.5, .5))
            if (x+shell.k*z)/shell.s > .999999 and 0 <= f.GetDistanceToPoint(p.radius(mid), 0., mid) <= .001:
                outer.append(f)
    cad.checked(len(outer) == 1, "Основная стенка в развёртке")
    curves = []
    span = math.tau-2*math.atan(shell.q)
    for end in (False, True):
        rim = tuple(cut_curves(com, outer[0], cut[end]))
        curves.extend((end, curve) for curve in rim)
        crests = () if end else p.crest_angles()
        for theta in (0., *crests, span):
            point = p.flat(end, theta)
            cad.checked(any(0 <= c.GetDistanceToPoint(*point) <= .001 for c in rim),
                        "Концы обоих торцов в развёртке")
    largest = 0.
    for end, curve in curves:
        lo, hi = curve.ParamMin, curve.ParamMax
        for i in range(401):
            pt = cad.coords(curve.GetPoint(lo+(hi-lo)*i/400))
            error = p.deviation(end, pt)
            cad.checked(math.isfinite(error), "Расстояние до расчётного среза")
            largest = max(largest, error)
    return largest


def measure(doc, snapshot, record):
    return measure_rims(doc, snapshot, record, Cone6(), read_planes, Measurement)


def measure_rims(doc, snapshot, record, element, read_sections, result):
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(element.dimensions)
    state, errors, stock, shift = (), {}, None, None
    try:
        com = cad.WindowsCom()
        q = com.query
        roles = snapshot.roles
        plane = q(roles["sectionPlane"], "IPlane3DByAngle")
        cad.checked(plane.Direction, "Направление плоскости торцов")
        seam = (-plane.Angle) % 360.
        if 360.-seam < 1e-9:
            seam = 0.
        cut = q(roles["sectionCut"], "ICutExtrusion")
        shell, state = sketch_state(snapshot, cut)
        stock = shell.height
        check_basis(shell, q(roles["shell"], "ISheetMetalBody"))
        lower = q(roles["lowerCut"], "ICutExtrusion")
        state += (lower.Depth(True), lower.Depth(False))
        step = shell.thickness*math.hypot(1., shell.slope)
        for cutter in (cut, lower):
            check_depth(cutter, shell.radius+step)

        def lines(role):
            edges = cad.model_objects(com, q(roles[role], "IFeature7"), 7, "IEdge")
            cad.checked(all(e.IsSketchEdge and e.IsStraight for e in edges), "Контур срезов")
            return [(cad.coords(e.GetPoint(True)), cad.coords(e.GetPoint(False))) for e in edges]

        # The stored lap may no longer fit a manually resized shell.
        # Read the axial intercepts directly from the live stock and cuts.
        sizes = read_sections(lines("lowerSketch"), lines("sectionSketch"), shell, seam)
        values.update(sizes, s=shell.thickness)
        if basis == "inner":
            for key in ("D", "d"):
                values[key] -= 2*step
        with _folded(doc, snapshot, record, lambda tree: tree) as folded:
            root = q(folded.roles["shell"].Part, "IFeature7")
            points, cones = contact_edge(com, root, folded.roles["cut"].Reference, shell, trimmed_base=True)
            width = (min(w for _, w in points)+max(w for _, w in points))/2
            if abs(width-saved["L"]) <= .001:
                width = saved["L"]
            p = element.prepare(dict(sizes, basis="outer", s=shell.thickness, L=width)).geometry
            shift = (shell.radius-sizes["D"]/2)/shell.slope-p.datum
            p = replace(p, shift=shift, extra=stock-p.stock-shift)
            check_transition(com, roles["profile"], p.shell)
            values["L"] = check_width(points, p)
            cuts = tuple(folded.roles[key].Reference for key in ("lowerCut", "sectionCut"))
            check_contact(com, cones, p, cuts)
    except Exception as exc:
        errors["model"] = str(exc) or "Не удалось измерить конус с двумя торцами."
    changes = {k: (saved[k], v) for k, v in values.items()
               if v is not None and abs(v-saved[k]) > tolerance(k)}
    for k, v in values.items():
        if v is not None and k not in changes:
            values[k] = saved[k]
    return result(**values, basis=basis, stock=stock, shift=shift, fingerprint=state,
                       unfolded=snapshot.unfolded, changes=changes, errors=errors)
