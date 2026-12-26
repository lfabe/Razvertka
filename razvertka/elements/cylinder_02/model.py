"""Trim the stock with a native two-sided extrusion on the ZX plane."""
import math

from razvertka.elements.cylinder_01.model import create_shell, change_shell, fold_shell
from razvertka.elements.cylinder_01.reader import TOL
from razvertka.kompas_v24.profile import edit_sketch
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ruled_lap_v24 import WindowsCom, check_bodies, check_flat, checked, coords, model_objects


def _ordered_lines(remaining, points, allow_horizontal=False):
    # Use both endpoints. Reversing any sketch segment must not reassign it
    # to a different edge when the sketch is updated.
    if allow_horizontal:
        # Two opposite rims may both be inclined. Project across the
        # parallel closing sides to find the rims, even after a rotation.
        nx, ny = points[-1][0]-points[0][0], points[-1][1]-points[0][1]
        dx, dy = -ny, nx
        if dx*(points[1][0]-points[0][0])+dy*(points[1][1]-points[0][1]) < 0:
            dx, dy = -dx, -dy
        wide = [e for e in remaining
                if abs((e.X2-e.X1)*dx+(e.Y2-e.Y1)*dy) > TOL*math.hypot(dx, dy)]
        checked(len(wide) == 2, "Стороны эскиза торца")
        line = min(wide, key=lambda e: (e.X1+e.X2)*nx+(e.Y1+e.Y2)*ny)
    elif len(points) == 5:
        # The ridge has two sides. Its left side has the leftmost midpoint
        # among the three lines spanning a nonzero width, even at zero slope.
        dx, dy = points[-2][0]-points[-1][0], points[-2][1]-points[-1][1]
        wide = [e for e in remaining
                if abs((e.X2-e.X1)*dx+(e.Y2-e.Y1)*dy) > TOL*math.hypot(dx, dy)]
        checked(len(wide) == 3, "Стороны эскиза двух срезов")
        line = min(wide, key=lambda e: (e.X1+e.X2)*dx+(e.Y1+e.Y2)*dy)
    else:
        slopes = [e for e in remaining if abs(e.X1-e.X2) > TOL and abs(e.Y1-e.Y2) > TOL]
        checked(len(slopes) == 1, "Наклонная сторона среза")
        line = slopes[0]
        dx, dy = points[1][0]-points[0][0], points[1][1]-points[0][1]
    reverse = (line.X2-line.X1)*dx + (line.Y2-line.Y1)*dy < 0.
    while True:
        yield line, reverse
        remaining.remove(line)
        if not remaining:
            return
        end = (line.X1, line.Y1) if reverse else (line.X2, line.Y2)
        matches = [(e, rev) for e in remaining
                   for rev, point in ((False, (e.X1, e.Y1)), (True, (e.X2, e.Y2)))
                   if math.dist(end, point) <= TOL]
        checked(len(matches) == 1, "Порядок отрезков среза")
        line, reverse = matches[0]


def project_contour(sketch, contour):
    points = []
    for point in contour:
        ok, u, v = sketch.GetPointProjectionToXY(*point)
        checked(ok, "Проекция контура на плоскость среза")
        points.append((u, v))
    return points


def _contour(com, sketch, contour, mark, allow_horizontal=False, original_points=None):
    points = project_contour(sketch, contour)
    with edit_sketch(com, sketch) as (_, geo):
        if mark is None:
            lines = [(geo.LineSegments.Add(), False) for _ in points]
        else:
            checked(geo.LineSegments.Count == len(points), "Число сторон эскиза среза")
            remaining = [com.query(geo.LineSegments.Item(i), "ILineSegment") for i in range(len(points))]
            lines = list(_ordered_lines(remaining, original_points or points, allow_horizontal))
        for (line, reverse), a, b in zip(lines, points, points[1:]+points[:1]):
            if reverse:
                a, b = b, a
            line.X1, line.Y1, line.X2, line.Y2 = *a, *b
            line.Style = 1
            checked(line.Update(), "Запись границы косого среза")
            if mark is not None:
                mark()


def trim(com, context, part, p, roles):
    def region(remove):
        return [(x, 0., z) for x, z in p.contour(remove=remove)]

    remove = bool(context.before and com.query(roles["slopeCut"], "ICutExtrusion").Cut)
    apply_cut(com, context, part, p, roles, "slope", part.DefaultObject(2), region(remove),
              "Косой срез", retry_contour=region(not remove))


def apply_cut(com, context, part, p, roles, prefix, plane, contour, name, *,
              allow_horizontal=False, original_points=None, depth=None, retry_depth=None,
              retry_contour=None):
    q = com.query
    container = q(part, "IModelContainer")
    if not context.before:
        sketch = q(container.Sketchs.Add(), "ISketch")
        sketch.Name = "Эскиз — " + name
        sketch.Plane = plane
        checked(sketch.Update(), "Эскиз среза")
        roles[prefix+"Sketch"] = q(sketch, "IModelObject")
    else:
        sketch = q(roles[prefix+"Sketch"], "ISketch")
    _contour(com, sketch, contour, context.mark, allow_horizontal, original_points)
    context.session.assert_current()
    if not context.before:
        cut = q(container.Extrusions.Add(26), "ICutExtrusion")
        cut.Sketch = sketch
        cut.Name = name
        cut.Cut = False
        cut.Direction = 2
        roles[prefix+"Cut"] = q(cut, "IModelObject")
    else:
        cut = q(roles[prefix+"Cut"], "ICutExtrusion")
    def rebuild(extent):
        for side in (True, False):
            cut.SetExtrusionType(side, 0)
            cut.SetDepth(side, extent)
        return cut.Update() and cut.Valid and not q(cut, "IFeature7").ObjectError

    extent = p.diameter + p.thickness if depth is None else depth
    valid = rebuild(extent)
    if not valid and retry_contour is not None and q(cut, "IFeature7").ObjectError == 34:
        # v24 can fail at the contact seam. Swap intersection and subtraction
        # on the same line, keeping the IDs of both the sketch and the cut.
        context.session.assert_current()
        remove = not cut.Cut
        _contour(com, sketch, retry_contour, context.mark or (lambda: None))
        context.session.assert_current()
        cut.Cut = remove
        valid = rebuild(extent)
    elif not valid and retry_depth is not None and q(cut, "IFeature7").ObjectError == 34:
        # A shaped section can instead use a different extent outside the sheet.
        context.session.assert_current()
        valid = rebuild(retry_depth)
    checked(valid, name)


def check_folded(com, part, roles, p):
    # A subtractive feature has faces but no separate ResultBodies on v24.
    check_bodies(com, roles["shell"])
    section = model_objects(com, com.query(roles["slopeCut"], "IFeature7"), 6, "IFace")
    checked(len(section) == 4, "Четыре участка косого торца")
    for face in section:
        x, _, z = coords(face.GetPoint(.5, .5))
        nx, ny, nz = coords(face.GetNormal(.5, .5))
        checked(face.IsPlanar and abs(z+p.height_at(x)-p.stock) <= TOL
                and abs(ny) < 1e-6 and abs(nx-p.slope*nz) < 1e-6, "Плоскость косого торца")

    return check_contact(com, part, p)


def check_contact(com, part, p, extra_angles=(), *, height_at=None):
    faces = model_objects(com, com.query(part, "IFeature7"), 6, "IFace")
    walls = [f for f in faces if f.IsCylinder]
    radius, b = p.diameter/2, math.radians(p.seam_angle)
    # Near the boundary the transition face can also be within tolerance.
    # Only the same two walls must be present across the entire overlap.
    pair = set(range(len(walls)))
    angles = [b + p.lap/radius*i/40 for i in range(41)]
    for t in (*angles, *extra_angles):
        x, y = radius*math.cos(t), radius*math.sin(t)
        height = p.height_at(x) if height_at is None else height_at(x,y)
        for factor in (0., .5, 1.):
            z = p.stock-factor*height
            pair = {j for j in pair if 0 <= walls[j].GetDistanceToPoint(x, y, z) <= TOL}
            checked(len(pair) >= 2, "Контакт нахлёста от прямого до косого торца")
    checked(len(pair) == 2, "Две поверхности контакта нахлёста")
    mid = radius-p.thickness/2
    fixed = [f for f in faces if f.IsPlanar and
             0 <= f.GetDistanceToPoint(mid*math.cos(b), mid*math.sin(b), p.stock-p.low/2) <= TOL]
    checked(len(fixed) == 1, "Продольная грань цилиндра")
    return fixed[0]


def flat_vertices(com, part, p, to_local=None):
    feature = com.query(part, "IFeature7")
    check_flat(com, feature, 4, p)
    b = math.radians(p.seam_angle)
    c, s = math.cos(b), math.sin(b)
    points = [coords(v.GetPoint()) for v in model_objects(com, feature, 8, "IVertex")
              if v.IsTopologyVertex]
    if to_local is not None:
        points = [to_local(*point) for point in points]
    vertices = [(x*c+y*s, y*c-x*s, p.stock-z) for x, y, z in points]
    lengths = [y for _, y, _ in vertices]
    checked(abs(min(lengths)) <= TOL and abs(max(lengths)-p.blank_length) <= TOL,
            "Длина развёртки с косым срезом")
    return vertices


def check_development(com, part, p):
    vertices = flat_vertices(com, part, p)
    # At the far end the contact is on the opposite side of the sheet.
    for i, height in enumerate(p.ends):
        point = (p.diameter/2-i*p.thickness, i*p.blank_length, height)
        checked(min(math.dist(point, v) for v in vertices) <= TOL, "Высота кромки шва")


def build(context, p, roles):
    return build_trimmed(context, p, roles, trim, check_folded, check_development)


def build_trimmed(context, p, roles, trim_shell, verify_folded, verify_flat, profile_plane=None):
    com = WindowsCom()
    session = context.session
    session.assert_current()
    doc = session.document if context.before else context.create_part()
    native = com.query(doc, "IKompasDocument3D")
    part = native.TopPart
    container = com.query(part, "ISheetMetalContainer")
    if not context.before:
        roles = {}
        plane = profile_plane(com, context, part, p, roles) if profile_plane else None
        roles.update(create_shell(com, part, container, p, plane))
    unfold = container.SheetMetalBendUnfoldParameters
    if context.before:
        if profile_plane:
            fold_shell(context, unfold)
            profile_plane(com, context, part, p, roles)
        change_shell(com, context, p, roles, unfold)
    session.assert_current()
    trim_shell(com, context, part, p, roles)
    return finish_trimmed(com, context, doc, native, part, unfold, roles, p, verify_folded, verify_flat)


def finish_trimmed(com, context, doc, native, part, unfold, roles, p, verify_folded, verify_flat,
                   *, view=None):
    session = context.session
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    fixed = verify_folded(com, part, roles, p)
    unfold.FixedFaces = fixed
    checked(unfold.UpdateParam() and unfold.IsCreated, "Параметры развёртки")
    for cycle in range(2):
        session.assert_current()
        unfold.Unfold = True
        checked(unfold.Unfold, "Разгибание обечайки со срезами")
        verify_flat(com, part, p)
        if cycle == 0 or not context.flat:
            unfold.Unfold = False
            checked(not unfold.Unfold, "Возврат к свёрнутой обечайке")
            check_bodies(com, roles["shell"])
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    else:
        com.fit(doc, native, context.flat, p if view is None else view)
    return roles
