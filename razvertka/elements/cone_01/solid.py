"""Build the upper sector and inspect the actual folded cone in v24."""
from dataclasses import dataclass
import math

import ruled_lap_v24 as cad
from geometry import shell_profile
from razvertka.kompas_v24.profile import edit_sketch
from ..cone_02.edit import _body
from ..cone_02.roles import _items
from ..cone_02.reader import _body_parameters, _read_shell
from .adapter import differences
from .model import Apex


def _section(study):
    radius, z = study.stop_diameter/2, study.stop
    profile = [(radius-study.shell.radial_step(), z), (0., study.apex_z),
               (study.tip/2, study.height), (radius, z)]
    return [(x, 0., z) for x, z in profile]


def _project(sketch, study):
    points = []
    for x, _, z in _section(study):
        ok, u, v = sketch.GetPointProjectionToXY(x, 0., z)
        cad.checked(ok, "Проекция сечения")
        points.append((u, v))
    return points


def add_apex(com, part, study):
    q = com.query
    geo = q(part, "IModelContainer")
    sketch = q(geo.Sketchs.Add(), "ISketch")
    sketch.Plane = part.DefaultObject(2)
    sketch.Name = "Сечение вершины"
    cad.checked(sketch.Update(), "Плоскость ZX")
    points = _project(sketch, study)
    with edit_sketch(com, sketch) as (_, drawing):
        for a, b in zip(points, points[1:]+points[:1]):
            line = drawing.LineSegments.Add()
            line.X1, line.Y1, line.X2, line.Y2 = *a, *b
            line.Style = 1
            cad.checked(line.Update(), "Сечение вершины")
    op = q(geo.Rotateds.Add(28), "IRotated")
    op.Name = "Острая вершина"
    op.Profile, op.Axis = sketch, part.DefaultObject(73)
    op.Direction = 0
    op.SetRotatedType(True, 0)
    op.SetAngle(True, 360.)
    cad.checked(op.Update() and op.Valid, "Соединение с вершиной")
    return q(sketch, "IModelObject"), q(op, "IModelObject")


def change_apex(com, obj, study, mark):
    with edit_sketch(com, obj) as (sketch, drawing):
        points = _project(sketch, study)
        cad.checked(drawing.LineSegments.Count == 4, "Сечение вершины")
        for i, (a, b) in enumerate(zip(points, points[1:]+points[:1])):
            line = com.query(drawing.LineSegments.Item(i), "ILineSegment")
            if math.dist((line.X1, line.Y1, line.X2, line.Y2), (*a, *b)) < 1e-9:
                continue
            line.X1, line.Y1, line.X2, line.Y2 = *a, *b
            cad.checked(line.Update(), "Изменение сечения вершины")
            mark()


@dataclass(frozen=True)
class Measurement:
    inputs: dict
    changes: dict
    errors: dict
    unfolded: bool = False

    @property
    def complete(self):
        return not self.errors


def _edge(com, root, cut, shell):
    points, spans = [], []
    cones = [f for f in cad.model_objects(com, root, 6, "IFace") if f.IsCone]
    for face in cones:
        if cad.coords(face.GetNormal(.5, .5))[2] >= 0:
            continue
        for obj in _items(face.LimitingEdges):
            edge = com.query(obj, "IEdge")
            if edge.IsArc or edge.IsStraight or com.query(edge.Owner, "IModelObject").Reference != cut:
                continue
            piece = cad.seam_points(edge.MathCurve, shell.height)
            if not piece:
                continue
            if any(abs(math.hypot(x, y)-shell.radius_at(z)) > .001 for x, y, z in piece):
                continue
            levels = [z for x, y, z in piece]
            spans.append((min(levels), max(levels)))
            points.extend((z, math.atan2(y, x)*shell.radius_at(z)) for x, y, z in piece)
    end = 0.
    for lo, hi in sorted(spans):
        cad.checked(abs(end-lo) <= .001, "Непрерывность кромки")
        end = hi
    cad.checked(points and abs(end-shell.height) <= .001, "Конец кромки")
    return sorted(points), cones


def _fit(points, shell, height, saved):
    lap = points[0][1]
    cad.checked(lap > 0, "Ширина шва")
    z, width = min(points, key=lambda pair: abs(pair[1]-.5*lap))
    candidates = [(saved["ending"], saved["T"]), ("straight", 0.)]
    if 0 < width < lap:
        # Invert smoothstep at an interior station, away from the flat endpoints.
        low, high = 0., 1.
        for _ in range(48):
            u = (low+high)/2
            if u*u*(3-2*u) < width/lap:
                low = u
            else:
                high = u
        candidates.extend([("oblique", (shell.height-z)*lap/width),
                           ("smooth", (shell.height-z)/u)])
    for style, run in candidates:
        try:
            study = Apex(2*shell.draft, height, shell.thickness, lap,
                         2*shell.radius_at(shell.height), run, style)
        except ValueError:
            continue
        if all(abs(study.width(min(z, study.stop))-w) <= .001 for z, w in points):
            return study
    raise ValueError("Форма кромки не соответствует выбранным окончаниям шва.")


def _verify(com, root, sketch, study, cones):
    section = _section(study)
    edges = cad.model_objects(com, com.query(sketch, "IFeature7"), 7, "IEdge")
    for a, b in zip(section, section[1:]+section[:1]):
        cad.checked(any(e.IsStraight and math.dist(cad.coords(e.GetPoint(i)), a) <= .001
                        and math.dist(cad.coords(e.GetPoint(not i)), b) <= .001
                        for e in edges for i in (True, False)), "Профиль вершины")
    vertices = [cad.coords(v.GetPoint()) for v in cad.model_objects(com, root, 8, "IVertex")
                if v.IsTopologyVertex]
    cad.checked(any(math.dist(v, section[1]) < 1e-6 for v in vertices), "Острая вершина на оси")
    p = study.shell

    def contact(z, fraction):
        r = p.R(z)
        angle = fraction*study.width(min(z, study.stop))/r
        return r*math.cos(angle), r*math.sin(angle), z

    wall, lip = sorted(cones, key=lambda f: f.GetDistanceToPoint(*contact(0., .5)))[:2]
    start = study.stop-study.runout
    for i in range(101):
        z = start*i/50 if i <= 50 else start+study.runout*(i-50)/50
        for fraction in (.1, .5, .9):
            cad.checked(all(0 <= f.GetDistanceToPoint(*contact(z, fraction)) <= .001
                            for f in (wall, lip)), "Контакт кромок нахлёста")


def _check_basis(shell, body):
    cad.checked(abs(shell.origin)*shell.radius <= .001, "Смещена свободная кромка профиля")
    cad.checked(body.UnfoldType == 0 and abs(body.BendCoefficient-.5) < 1e-9,
                "Требуется коэффициент нейтрального слоя 0,50")


def _check_transition(com, profile, study):
    # The development uses the two tangent transition arcs. Their centres
    # and radii must still agree after a manual edit of the base sketch.
    arcs = cad.model_objects(com, com.query(profile, "IFeature7"), 7, "IEdge")
    measured = [(cad.coords(e.MathCurve.GetCentre()), e.MathCurve.Radius) for e in arcs]
    for spec in shell_profile(study.shell)[1:3]:
        cad.checked(any(math.dist(center, (*spec["center"], 0.)) <= .001 and
                        abs(radius-spec["radius"]) <= .001 for center, radius in measured),
                    "Изменены дуги перехода у шва")


def measure(doc, snapshot, saved):
    com = cad.WindowsCom()
    data = {}
    try:
        shell = _read_shell(snapshot, *_body_parameters(snapshot, {}))
        height = (shell.radius-shell.thickness*math.cos(math.radians(shell.draft)))/shell.slope
        data.update(A=2*shell.draft, H=height, s=shell.thickness, h=height-shell.height)
        _check_basis(shell, com.query(snapshot.roles["shell"], "ISheetMetalBody"))
        root = _body(com, com.query(doc, "IKompasDocument3D").TopPart, snapshot)
        points, cones = _edge(com, root, snapshot.roles["cut"].Reference, shell)
        study = _fit(points, shell, height, saved)
        data.update(L=study.lap, T=study.runout, ending=study.ending)
        _check_transition(com, snapshot.roles["profile"], study)
        _verify(com, root, snapshot.roles["tipSketch"], study, cones)
        changed = differences(saved, data)
        return Measurement({k: data[k] if k in changed else saved[k] for k in data}, changed, {})
    except Exception as exc:
        return Measurement(data, {}, {"model": str(exc)})
