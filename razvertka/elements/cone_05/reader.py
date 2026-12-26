"""Read both live sections, the folded cut and contact surfaces of ID 215."""
from dataclasses import dataclass, replace
import math

import ruled_lap_v24 as cad
from ..cone_02.reader import _folded
from ..cone_03.adapter import tolerance
from .adapter import Cone5
from .geometry import EccentricCone
from .profile import SectionArc, read_sections
from .trim import COUNT, SPLIT_FRACTION, native_profiles


@dataclass(frozen=True)
class Measurement:
    D: float
    d: float
    H: float
    X: float
    B: float
    s: float
    L: float
    basis: str
    unfolded: bool
    fingerprint: tuple
    changes: dict
    errors: dict

    @property
    def stock(self):
        return self.H

    @property
    def complete(self):
        return not self.errors and all(getattr(self, k) is not None for k in Cone5.dimensions)


def wire(com, sketch):
    edges = cad.model_objects(com, com.query(sketch, "IFeature7"), 7, "IEdge")
    cad.checked(len(edges) == 5 and all(e.IsSketchEdge and e.IsArc for e in edges),
                "Пять дуг профиля")
    return [SectionArc(cad.coords(e.MathCurve.GetCentre()), e.MathCurve.Radius, e.GetLength(1),
                       tuple(cad.coords(e.GetPoint(end)) for end in (True, False))) for e in edges]


def rulings(loft):
    result = []
    for i in range(loft.EdgesCount):
        for first in (True, False):
            ok, x, y, z, t, _ = loft.GetEdgePointParam(i, first)
            if not ok or not all(map(math.isfinite, (x, y, z, t))):
                raise ValueError("Не удалось прочитать образующую обечайки.")
            result.append((round(x, 7), round(y, 7), round(z, 7), round(t, 10)))
    return tuple(result)


def fingerprint(snapshot):
    com = cad.WindowsCom()
    q = com.query
    roles = snapshot.roles
    body = q(roles["shell"], "ISheetMetalBody")
    ruled = q(body, "ISheetMetalRuledShell")
    loft = q(body, "ISheetMetalLinearRuledShell")
    cad.checked(body.ThicknessDirection and body.UnfoldType == 0 and
                abs(body.BendCoefficient-.5) < 1e-9 and ruled.RuledBorder == 1 and
                not ruled.UseSegmentation and not loft.AutoSegmentation and loft.EdgesCount == 6,
                "Настройки обечайки по двум профилям")
    def point(pt):
        return tuple(round(x, 7) for x in pt)
    def arcs(role):
        return tuple(sorted((point(a.center), round(a.radius, 7), round(a.length, 7),
                             tuple(sorted(map(point, a.ends)))) for a in wire(com, roles[role])))
    edges = cad.model_objects(com, q(roles["trimSketch"], "IFeature7"), 7, "IEdge")
    cad.checked(len(edges) == COUNT+3 and all(e.IsSketchEdge and e.IsStraight for e in edges),
                "Отрезки подрезки")
    lines = tuple(sorted(tuple(sorted(point(cad.coords(e.GetPoint(end))) for end in (True, False)))
                         for e in edges))
    return body.Thickness, arcs("profile"), arcs("upperProfile"), lines, rulings(loft)


def panel_width(bottom, split):
    """Locate the cut from the lower guide, independently of the saved L."""
    width = (split-math.tau)*bottom/(2*SPLIT_FRACTION)
    if not math.isfinite(width) or width <= 0:
        raise ValueError("Не удалось определить границу площадок нахлёста.")
    return width


def spans_on_lip(com, faces, p, frame=None):
    # The main wall and the last inside panel meet at the cut. The latter
    # is the smaller of the two contact faces near the small opening.
    pt = (frame or p).contact(p.height*.9, .98)
    pair = sorted((f for f in faces if not f.IsPlanar), key=lambda f:f.GetDistanceToPoint(*pt))[:2]
    cad.checked(len(pair) == 2, "Грани шва")
    lip = min(pair, key=lambda f:f.GetArea(0))
    spans = []
    edges = lip.LimitingEdges
    cad.checked(isinstance(edges, (tuple, list)) and (frame is not None or len(edges) >= COUNT),
                "Проверьте кромку нахлёста и пересекающие её операции")
    for raw in edges:
        e = com.query(raw, "IEdge")
        if e.IsStraight or e.IsArc:
            continue
        c = e.MathCurve
        a, b = c.ParamMin, c.ParamMax
        def sample(t):
            x, y, z = cad.coords(c.GetPoint(t))
            if frame is not None:
                x,y,z = frame.inverse((x,y,z))
            r = p.bottom/2-p.k*z
            width = r*math.remainder(math.atan2(y, x-p.u*z)-p.b, math.tau)
            return z,width,math.hypot(x-p.u*z,y)-r

        first,last = sample(a),sample(b)
        if abs(first[0]-last[0]) <= .001:
            continue
        intervals = 1
        if frame is not None:
            # v24 can merge neighbouring line cuts on a small transition.
            # Invert the logarithmic height spacing in trim.cut_path. Keep
            # both endpoints of every actual edge and eight steps per span.
            def index(z):
                return round(COUNT*math.log1p(-2*p.k*z/p.bottom)/math.log(p.top/p.bottom))
            intervals = abs(index(last[0])-index(first[0]))
            cad.checked(1<=intervals<=COUNT, "Границы участков подрезки")
        n = 8*intervals
        samples = [first,*(sample(a+(b-a)*i/n) for i in range(1,n)),last]
        if first[0]>last[0]:
            samples.reverse()
        spans.extend(samples[i:i+9] for i in range(0,n,8))
    cad.checked(len(spans) == COUNT, "Полная подрезка нахлёста")
    return sorted(spans)


def check_spans(p, spans):
    z = 0.
    for row in spans:
        if not row or abs(row[0][0]-z) > .001:
            raise ValueError("Разрыв подрезки нахлёста.")
        for h, w, gap in row:
            if not (z-.001 <= h <= p.height+.001 and abs(w-p.lap) <= .001 and abs(gap) <= .001):
                raise ValueError(f"Отклонение шва при z = {h:.3f} мм. Ширина {w:.6f}, зазор {gap:.6f} мм.")
            z = h
    if not spans or abs(z-p.height) > .001:
        raise ValueError("Нахлёст не достигает верхнего торца.")
    return p.lap


def check_contact(faces, p):
    curved = [f for f in faces if not f.IsPlanar]
    def near(z, fraction):
        return sorted(curved, key=lambda f:f.GetDistanceToPoint(*p.contact(z, fraction)))[:2]
    main, first = sorted(near(p.height*.5, .01), key=lambda f:-f.GetArea(0))
    last = min(near(p.height*.9, .98), key=lambda f:f.GetArea(0))
    cad.checked(first.Reference != last.Reference and main.Reference != last.Reference,
                "Две площадки нахлёста")
    for i in range(41):
        z = p.height*(i/40)
        for f in (.01, .5, .99):
            pt = p.contact(z, f)
            cad.checked(0 <= main.GetDistanceToPoint(*pt) <= .001 and
                        any(0 <= face.GetDistanceToPoint(*pt) <= .001 for face in (first, last)),
                        f"Контакт у шва на высоте {z:.3f} мм")


def measure(doc, snapshot, record):
    com = cad.WindowsCom()
    q = com.query
    roles = snapshot.roles
    basis = record.input["basis"]
    saved = dict(record.input, L=record.seam["width"])
    values = dict.fromkeys(Cone5.dimensions)
    state, errors = (), {}
    try:
        state = fingerprint(snapshot)
        wires = [wire(com, roles[k]) for k in ("profile", "upperProfile")]
        values.update(read_sections(*wires), s=state[0])
        # Rulings are stored in lower/upper pairs. The fifth pair marks
        # the start of the cut panel. Confirm the estimate on the folded edge.
        width = panel_width(values["D"], state[-1][2*4][3])
        p = EccentricCone(*(values[k] for k in Cone5.dimensions[:-1]), width)
        if basis == "inner":
            values.update(zip(("D", "d"), p.inner))
        with _folded(doc, snapshot, record, lambda tree:tree, fingerprint) as folded:
            root = q(folded.roles["shell"].Part, "IFeature7")
            faces = cad.model_objects(com, root, 6, "IFace")
            spans = spans_on_lip(com, faces, p)
            widths = [w for row in spans for _, w, _ in row]
            if max(abs(w-p.lap) for w in widths) > .001:
                p = replace(p, lap=(max(widths)+min(widths))/2)
            values["L"] = check_spans(p, spans)
            check_contact(faces, p)
        for observed, specs in zip(wires, native_profiles(p)):
            for spec in specs:
                cad.checked(any(math.dist(a.center[:2], spec["center"]) <= .001
                                and abs(a.radius-spec["radius"]) <= .001
                                and abs(a.length-spec["radius"]*math.radians(spec["sweep_deg"])) <= .001
                                for a in observed), "Проверка переходных дуг")
    except Exception as exc:
        errors["model"] = str(exc) or "Не удалось подтвердить смещённый конус."
    changes = {k:(saved[k], v) for k, v in values.items()
               if v is not None and abs(saved[k]-v) > tolerance(k)}
    for k, v in values.items():
        if v is not None and k not in changes:
            values[k] = saved[k]
    return Measurement(**values, basis=basis, unfolded=snapshot.unfolded,
                       fingerprint=state, changes=changes, errors=errors)
