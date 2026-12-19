"""Trim the stock with a native two-sided extrusion on the ZX plane."""
import math

from razvertka.elements.cylinder_01.model import create_shell, change_shell
from razvertka.elements.cylinder_01.reader import TOL
from razvertka.kompas_v24.profile import edit_sketch
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ruled_lap_v24 import WindowsCom, check_bodies, check_flat, checked, coords, model_objects


def _contour(com, sketch, p, mark):
    points = []
    for x, z in p.contour():
        ok, u, v = sketch.GetPointProjectionToXY(x, 0., z)
        checked(ok, "Проекция среза на ZX")
        points.append((u, v))
    with edit_sketch(com, sketch) as (_, geo):
        if mark is None:
            lines = [geo.LineSegments.Add() for _ in range(4)]
        else:
            checked(geo.LineSegments.Count == 4, "Четыре стороны среза")
            # Order by connectivity, starting on the sloping line. Keep each
            # segment's identity even if KOMPAS reordered the collection.
            remaining = [com.query(geo.LineSegments.Item(i), "ILineSegment") for i in range(4)]
            lines = []
            for i in range(4):
                if not i:
                    matches = [e for e in remaining if abs(e.X1-e.X2) > TOL and abs(e.Y1-e.Y2) > TOL]
                else:
                    last = lines[-1]
                    matches = [e for e in remaining if math.dist((e.X1,e.Y1), (last.X2,last.Y2)) < TOL]
                checked(len(matches) == 1, "Порядок отрезков среза")
                lines.append(matches[0])
                remaining.remove(matches[0])
        for line, a, b in zip(lines, points, points[1:]+points[:1]):
            line.X1, line.Y1, line.X2, line.Y2 = *a, *b
            line.Style = 1
            checked(line.Update(), "Запись границы косого среза")
            if mark is not None:
                mark()


def _cut(com, context, part, p, roles):
    q = com.query
    container = q(part, "IModelContainer")
    if not context.before:
        sketch = q(container.Sketchs.Add(), "ISketch")
        sketch.Name = "Плоскость среза цилиндра"
        sketch.Plane = part.DefaultObject(2)
        checked(sketch.Update(), "Эскиз на ZX")
        roles["slopeSketch"] = q(sketch, "IModelObject")
    else:
        sketch = q(roles["slopeSketch"], "ISketch")
    _contour(com, sketch, p, context.mark)
    context.session.assert_current()
    if not context.before:
        cut = q(container.Extrusions.Add(26), "ICutExtrusion")
        cut.Sketch = sketch
        cut.Name = "Косой срез"
        cut.Cut = False
        cut.Direction = 2
        roles["slopeCut"] = q(cut, "IModelObject")
    else:
        cut = q(roles["slopeCut"], "ICutExtrusion")
    for side in (True, False):
        cut.SetExtrusionType(side, 0)
        cut.SetDepth(side, p.diameter + p.thickness)
    checked(cut.Update() and cut.Valid and not q(cut, "IFeature7").ObjectError, "Косой срез")


def check_folded(com, part, roles, p):
    # A subtractive feature has faces but no separate ResultBodies on v24.
    check_bodies(com, roles["shell"])
    root = com.query(part, "IFeature7")
    faces = model_objects(com, root, 6, "IFace")
    walls = [f for f in faces if f.IsCylinder]
    section = model_objects(com, com.query(roles["slopeCut"], "IFeature7"), 6, "IFace")
    checked(len(section) == 4, "Четыре участка косого торца")
    for face in section:
        x, _, z = coords(face.GetPoint(.5, .5))
        nx, ny, nz = coords(face.GetNormal(.5, .5))
        checked(face.IsPlanar and abs(z+p.height_at(x)-p.stock) <= TOL
                and abs(ny) < 1e-6 and abs(nx-p.slope*nz) < 1e-6, "Плоскость косого торца")

    radius, b = p.diameter/2, math.radians(p.seam_angle)
    pair = None
    # At the first station the transition face shares the lip boundary.
    for i in (*range(1, 41), 0):
        t = b + p.lap/radius*i/40
        x, y = radius*math.cos(t), radius*math.sin(t)
        for factor in (0., .5, 1.):
            z = p.stock-factor*p.height_at(x)
            at = {j for j, f in enumerate(walls) if 0 <= f.GetDistanceToPoint(x, y, z) <= TOL}
            pair = at if pair is None else pair & at
            checked(len(pair) == 2, "Контакт нахлёста от прямого до косого торца")
    mid = radius-p.thickness/2
    fixed = [f for f in faces if f.IsPlanar and
             0 <= f.GetDistanceToPoint(mid*math.cos(b), mid*math.sin(b), p.stock-p.low/2) <= TOL]
    checked(len(fixed) == 1, "Продольная грань цилиндра")
    return fixed[0]


def check_development(com, part, p):
    feature = com.query(part, "IFeature7")
    check_flat(com, feature, 4, p)
    b = math.radians(p.seam_angle)
    c, s = math.cos(b), math.sin(b)
    points = [coords(v.GetPoint()) for v in model_objects(com, feature, 8, "IVertex")
              if v.IsTopologyVertex]
    vertices = [(x*c+y*s, y*c-x*s, p.stock-z) for x, y, z in points]
    lengths = [y for _, y, _ in vertices]
    checked(abs(min(lengths)) <= TOL and abs(max(lengths)-p.blank_length) <= TOL,
            "Длина развёртки с косым срезом")
    # At the far end the contact is on the opposite side of the sheet.
    for i, height in enumerate(p.ends):
        point = (p.diameter/2-i*p.thickness, i*p.blank_length, height)
        checked(min(math.dist(point, v) for v in vertices) <= TOL, "Высота кромки шва")


def build(context, p, roles):
    com = WindowsCom()
    session = context.session
    session.assert_current()
    doc = session.document if context.before else context.create_part()
    native = com.query(doc, "IKompasDocument3D")
    part = native.TopPart
    container = com.query(part, "ISheetMetalContainer")
    if not context.before:
        roles = create_shell(com, part, container, p)
    unfold = container.SheetMetalBendUnfoldParameters
    if context.before:
        change_shell(com, context, p, roles, unfold)
    session.assert_current()
    _cut(com, context, part, p, roles)
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    fixed = check_folded(com, part, roles, p)
    unfold.FixedFaces = fixed
    checked(unfold.UpdateParam() and unfold.IsCreated, "Параметры развёртки")
    for cycle in range(2):
        session.assert_current()
        unfold.Unfold = True
        checked(unfold.Unfold, "Разгибание цилиндра с косым срезом")
        check_development(com, part, p)
        if cycle == 0 or not context.flat:
            unfold.Unfold = False
            checked(not unfold.Unfold, "Возврат к цилиндру")
            check_bodies(com, roles["shell"])
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    else:
        com.fit(doc, native, context.flat, p)
    return roles
