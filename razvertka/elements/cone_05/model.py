"""Create or edit an eccentric v24 two-section sheet and its trimmed lap."""
import math

import ruled_lap_v24 as cad
from razvertka.kompas_v24.profile import edit_sketch, sketch_arcs, update_arcs
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ..cone_02.edit import _body
from .trim import angles, cut_path, native_profiles
from .reader import check_contact, check_spans, spans_on_lip


def _normal(p):
    x, y = math.cos(p.b), math.sin(p.b)
    z = p.k-p.u*x
    return tuple(v/math.hypot(1, z) for v in (x, y, z))


def _fixed(faces, p):
    mid = p.contact(p.height/2, 0.)
    pt = tuple(v-p.thickness*n/2 for v, n in zip(mid, _normal(p)))
    fixed = [f for f in faces if f.IsPlanar and 0 <= f.GetDistanceToPoint(*pt) <= .001]
    cad.checked(len(fixed) == 1, "Неподвижная грань шва")
    return fixed[0]


def _outer(face, p):
    s = face.MathSurface
    u, v = (s.ParamUMax+s.ParamUMin)/2, (s.ParamVMax+s.ParamVMin)/2
    x, y, z = cad.coords(face.GetPoint(u, v))
    a, b, _ = cad.coords(face.GetNormal(u, v))
    return (x-z*p.u)*a+y*b > 0


def _side(faces, p):
    normal = _normal(p)
    chain = [f for f in faces if f.IsPlanar and
             sum(x*y for x, y in zip(normal, cad.coords(f.GetNormal(.5, .5)))) > .999999]
    cad.checked(len(chain) == 5, "Пять наружных участков развёртки")
    return chain


def _border(com, geo, roles, chain, p, corrections, origin=None):
    if origin is None:
        current = max(chain, key=lambda f:f.GetArea(0))
    else:
        current, = [f for f in chain if 0 <= f.GetDistanceToPoint(*origin) <= .001]
    chain.remove(current)
    while chain:
        nxt, = [f for f in chain if f.IsConnectedWith(current)]
        prev, current = current, nxt
        chain.remove(current)
    if "trimSketch" in roles:
        sk = com.query(roles["trimSketch"], "ISketch")
    else:
        sk = geo.Sketchs.Add()
        sk.Name = "Подрезка нахлёста"
        sk.Plane = current
        cad.checked(sk.Update(), "Эскиз подрезки")
        roles["trimSketch"] = com.query(sk, "IModelObject")

    def project(point):
        ok, x, y = sk.GetPointProjectionToXY(*point)
        cad.checked(ok, "Проекция на эскиз подрезки")
        return complex(x, y)

    # Select the shared ruling and identify its large end by the panel width.
    first = last = None
    for e in cad.edges(com, current):
        if e.IsStraight:
            pts = [cad.coords(e.GetPoint(flag)) for flag in (True, False)]
            if 0 <= prev.GetDistanceToPoint(*pts[0]) <= .001:
                first = pts
            else:
                last = pts
    cad.checked(first and last, "Образующие площадки подрезки")
    first.sort(key=lambda a:min(math.dist(a, b) for b in last), reverse=True)
    last.sort(key=lambda b:math.dist(first[0], b))
    o, d = map(project, first)
    cad.checked(abs(abs(d-o)-p.generator(angles(p)[0])) <= .001, "Образующая площадки")
    axis = (d-o)/abs(d-o)
    flip = ((project(last[0])-o)/axis).imag < 0

    def local(v):
        return axis*(v.conjugate() if flip else v)

    points = [o+local(v) for v in cut_path(p, corrections)]
    return points+[project(last[1])+local(10+2j), project(last[0])+local(-10+2j), points[0]]


def _write(com, obj, points, mark):
    with edit_sketch(com, obj) as (_, geo):
        lines = geo.LineSegments
        new = lines.Count == 0
        cad.checked(new or lines.Count == len(points)-1, "Число отрезков подрезки")
        for i, (a, b) in enumerate(zip(points, points[1:])):
            line = lines.Add() if new else com.query(lines.Item(i), "ILineSegment")
            line.X1, line.Y1, line.X2, line.Y2 = a.real, a.imag, b.real, b.imag
            line.Style = 1
            cad.checked(line.Update(), "Контур подрезки")
            if mark:
                mark()


def _shell(com, context, part, geo, container, p, roles):
    q = com.query
    lower, upper = native_profiles(p)
    if context.before:
        plane = q(roles["upperPlane"], "IPlane3DByOffset")
        if abs(plane.Offset-p.height) > 1e-9:
            plane.Offset = p.height
            cad.checked(plane.Update(), "Высота малого торца")
            context.mark()
        for key, w in (("profile", lower), ("upperProfile", upper)):
            context.session.assert_current()
            with edit_sketch(com, roles[key]) as (_, g):
                update_arcs(com, g, w, context.mark)
        sm = q(roles["shell"], "ISheetMetalBody")
        # API7 retains the old parameters of the rulings even when the
        # angular spans of both guide sketches have already changed.
        loft = q(sm, "ISheetMetalLinearRuledShell")
        for first, wire, z in ((True, lower, 0.), (False, upper, p.height)):
            t = 0.
            for i, spec in enumerate(wire, 1):
                t += math.radians(spec["sweep_deg"])
                data = loft.GetEdgePointParam(i, first)
                cad.checked(data[0] and math.isfinite(data[4]), "Параметр образующей")
                if abs(data[4]-t) > 1e-9:
                    cad.checked(loft.SetEdgePointParam(i, first, *spec["end"], z, t, None),
                                "Перенос образующей обечайки")
        sm.Thickness = p.thickness
        cad.checked(roles["shell"].Update() and roles["shell"].Valid, "Обновление обечайки")
        context.mark()
        return
    xy = part.DefaultObject(1)
    base = cad.sketch_profile(com, geo, xy, sketch_arcs(lower), "Профиль основания")
    plane = q(q(part, "IAuxiliaryGeomContainer").Planes3D.Add(14), "IPlane3DByOffset")
    plane.BasePlane, plane.Direction, plane.Offset = xy, True, p.height
    plane.Name = "Плоскость малого торца"
    cad.checked(plane.Update() and plane.Valid, "Плоскость малого торца")
    top = cad.sketch_profile(com, geo, plane, sketch_arcs(upper), "Смещённый профиль")
    sm = q(container.SheetMetalLinearRuledShells.Add(), "ISheetMetalBody")
    sm.Sketch, sm.OperationResult = base, 1
    sm.Thickness, sm.ThicknessDirection = p.thickness, True
    sm.UnfoldType, sm.BendCoefficient = 0, .5
    shell = q(sm, "ISheetMetalRuledShell")
    shell.RuledBorder, shell.UseSegmentation = 1, False
    loft = q(sm, "ISheetMetalLinearRuledShell")
    loft.Sketch2, loft.AutoSegmentation = top, False
    obj = q(sm, "IModelObject")
    obj.Name = "Конический патрубок со смещением"
    cad.checked(obj.Update() and obj.Valid, "Обечайка по двум профилям")
    roles.update(profile=q(base, "IModelObject"), upperPlane=q(plane, "IModelObject"),
                 upperProfile=q(top, "IModelObject"), shell=obj)


class ConeSurface:
    strips = bends = 5
    origin = None

    def __init__(self,p):
        self.cone = p
        self.frame = None

    def shell(self,com,context,part,geo,container,roles):
        _shell(com,context,part,geo,container,self.cone,roles)

    def fixed(self,faces):
        return _fixed(faces,self.cone)

    def outer(self,face):
        return _outer(face,self.cone)

    def side(self,faces):
        return _side(faces,self.cone)

    def check(self,context,com,body):
        error = rim_deviation(com,body,self.cone)
        context.notice = f"Отклонение на проверенных точках торцов основной стенки в развёртке до {error:.4f} мм."


def build(context, p, roles):
    return build_with_lap(context,ConeSurface(p),roles)


def build_with_lap(context,surface,roles):
    """A two-profile sheet with a constant lap trimmed on its final conical panel."""
    p = surface.cone
    session = context.session
    session.assert_current()
    com = cad.WindowsCom()
    q = com.query
    doc = session.document if context.before else context.create_part()
    native = q(doc, "IKompasDocument3D")
    part = native.TopPart
    container = q(part, "ISheetMetalContainer")
    geo = q(part, "IModelContainer")
    params = container.SheetMetalBendUnfoldParameters
    if context.before and params.Unfold:
        params.Unfold = False
        cad.checked(not params.Unfold, "Сворачивание детали")
        context.mark()
    surface.shell(com, context, part, geo, container, roles)

    def faces():
        return cad.model_objects(com, q(part, "IFeature7"), 6, "IFace")

    def bend(kind, side):
        count = surface.bends if kind == 536 else surface.strips
        cad.checked(len(side) == count, "Число участков при разгибании или сгибании")
        op = container.SheetMetalBendedStraightens.Add(kind)
        op.FixedFace = surface.fixed(faces())
        op.BendObjects = com.client.VARIANT(com.pc.VT_ARRAY|com.pc.VT_DISPATCH, side)
        cad.checked(op.Update() and op.Valid, "Разогнуть" if kind == 536 else "Согнуть")
        return q(op, "IModelObject")

    corrections = None
    for attempt in range(2):
        session.assert_current()
        if not context.before and attempt == 0:
            roles["unbend"] = bend(536, [f for f in faces() if not f.IsPlanar and surface.outer(f)])
            border = _border(com, geo, roles, surface.side(faces()), p, None, surface.origin)
            _write(com, roles["trimSketch"], border, None)
            cut = container.SheetMetalCuts.Add()
            cut.Sketch, cut.CutType, cut.Body, cut.Cut = (q(roles["trimSketch"], "ISketch"), 0,
                                                     q(roles["shell"], "ISheetMetalBody"), True)
            cad.checked(cut.Update() and cut.Valid, "Вырез нахлёста")
            roles["cut"] = q(cut, "IModelObject")
            roles["rebend"] = bend(537, surface.side(faces()))
        else:
            history = q(doc, "IKompasDocument3D1")
            original = history.RollBackFeature
            try:
                history.RollBackFeature = q(roles["trimSketch"], "IFeature7")
                border = _border(com, geo, roles, surface.side(faces()), p, corrections, surface.origin)
            finally:
                history.RollBackFeature = original
            session.assert_current()
            _write(com, roles["trimSketch"], border, context.mark)
            native.RebuildDocument()
        spans = spans_on_lip(com, faces(), p, surface.frame)
        try:
            check_spans(p, spans)
            break
        except ValueError:
            if attempt:
                raise
            # Compensate local width transfer error at each vertex once.
            # A radial defect or missing section cannot be accepted this way.
            residual = [(min(w for _, w, _ in row)+max(w for _, w, _ in row))/2-p.lap
                        for row in spans]
            cad.checked(max(map(abs, residual)) < .02, "Точность переноса подрезки")
            corrections = [residual[0]]+[(a+b)/2 for a, b in zip(residual, residual[1:])]+[residual[-1]]
    session.assert_current()
    check_contact(faces(), surface.frame or p)
    if not context.before:
        params.FixedFaces = surface.fixed(faces())
        cad.checked(params.UpdateParam() and params.IsCreated, "Параметры развёртки")
    snapshot = rebuild_and_inspect(session, context.before.record) if context.before else None

    def body():
        return _body(com, part, snapshot) if snapshot else cad.check_bodies(com, part)

    body()
    for cycle in range(2):
        session.assert_current()
        params.Unfold = True
        cad.checked(params.Unfold, "Развёртка")
        cad.check_flat(com, body(), surface.strips, p)
        if cycle == 0:
            surface.check(context,com,body())
        if cycle == 0 or not context.flat:
            params.Unfold = False
            cad.checked(not params.Unfold, "Сгибание")
            body()
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    return roles


def rim_deviation(com, root, p):
    """Compare sampled outer ends with the independent neutral development."""
    from .development import develop

    faces = cad.model_objects(com, root, 6, "IFace")
    main = max(_side(faces, p), key=lambda f:f.GetArea(0))
    curves = [e.MathCurve for e in cad.edges(com, main) if not e.IsStraight]
    cad.checked(len(curves) >= 2, "Границы развёртки")
    a, b = p.contact(0., 0.), p.contact(p.height, 0.)
    x, y, z = axis = tuple((j-i)/p.generator(p.b) for i, j in zip(a, b))
    u, v, w = _normal(p)
    transverse = (y*w-z*v, z*u-x*w, x*v-y*u)
    panels, _ = develop(p, native=True)
    rim = panels[0]
    largest = 0.
    for i in range(41):
        for pt in rim[round((len(rim)-1)*i/40)]:
            point = tuple(o+pt.real*g+pt.imag*t for o, g, t in zip(a, axis, transverse))
            error = min(c.GetDistanceToPoint(*point) for c in curves)
            cad.checked(math.isfinite(error) and error >= 0, "Измерение торцов в развёртке")
            largest = max(largest, error)
    return largest
