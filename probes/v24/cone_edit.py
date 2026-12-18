"""V06: edit the two existing sketches and the sheet shell in their own document."""
from contextlib import contextmanager
import math

from geometry import flat_lap_curves, shell_profile
from probes.v24.cone_reader import measure_cone
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ruled_lap_v24 import WindowsCom, check_flat, checked, coords, edges, model_objects


@contextmanager
def _sketch(com, obj):
    sketch = com.query(obj, "ISketch")
    doc = sketch.BeginEdit()
    checked(doc is not None, "Открытие эскиза")
    try:
        view = com.query(doc, "IKompasDocument2D").ViewsAndLayersManager.Views.ActiveView
        yield sketch, com.query(view, "IDrawingContainer")
    finally:
        checked(sketch.EndEdit(), "Завершение эскиза")


def _profile(com, obj, p):
    # Match the four arcs by connectivity, independent of their collection order.
    with _sketch(com, obj) as (_, geo):
        checked(geo.Arcs.Count == 4, "Четыре дуги профиля")
        arcs = [com.query(geo.Arcs.Item(i), "IArc") for i in range(4)]
        ordered = []
        point = None
        while arcs:
            if point is None:
                matches = [a for a in arcs if (a.Angle2-a.Angle1) % 360 > 180 and not a.Direction]
            else:
                matches = [a for a in arcs if math.dist((a.X1, a.Y1), point) <= .001]
            checked(len(matches) == 1, "Порядок дуг профиля")
            arc = matches[0]
            point = arc.X2, arc.Y2
            ordered.append(arc)
            arcs.remove(arc)
        changed = False
        for arc, spec in zip(ordered, shell_profile(p)):
            old = (arc.Xc, arc.Yc, arc.Radius, arc.Angle1, arc.Angle2)
            new = (*spec["center"], spec["radius"], spec["start_deg"], spec["end_deg"])
            if all(abs(x-y) < 1e-9 for x, y in zip(old, new)) and not arc.Direction:
                continue
            arc.Xc, arc.Yc, arc.Radius, arc.Angle1, arc.Angle2 = new
            arc.Direction = False
            checked(com.query(arc, "IDrawingObject").Update(), "Изменение дуги профиля")
            changed = True
    return changed


def _lip(com, part, p):
    # Keep the sketch active for projection, with the cut still rolled back.
    faces = model_objects(com, com.query(part, "IFeature7"), 6, "IFace")
    chain = []
    for face in faces:
        if face.IsPlanar:
            x, _, z = coords(face.GetNormal(.5, .5))
            if -(x+p.k*z)/p.s > .999999:
                chain.append(face)
    checked(len(chain) == 4, "Участки развёрнутой обечайки")
    last = max(chain, key=lambda f: f.GetArea(0))
    chain.remove(last)
    while chain:
        adjacent = [f for f in chain if last.IsConnectedWith(f)]
        checked(len(adjacent) == 1, "Переход к площадке нахлёста")
        previous, last = last, adjacent[0]
        chain.remove(last)
    return last, previous


def _contour(com, sketch, lip, transition, p):
    """Use the newly developed face, including the actual neutral layer and bevel."""
    rims = sorted((e for e in edges(com, lip) if e.IsArc), key=lambda e: e.MathCurve.Radius)
    checked(len(rims) == 2, "Обе дуги площадки")
    small, large = rims
    ends = [coords(large.GetPoint(flag)) for flag in (True, False)]
    ends.sort(key=lambda pt: transition.GetDistanceToPoint(*pt))
    checked(0 <= transition.GetDistanceToPoint(*ends[0]) <= .001, "Начало шва")

    def project(point):
        ok, x, y = sketch.GetPointProjectionToXY(*point)
        checked(ok, "Проекция на плоскость подрезки")
        return complex(x, y)

    center = project(coords(small.MathCurve.GetCentre()))
    start, end = (project(pt) - center for pt in ends)
    axis = start / abs(start)
    mirror = (end/start).imag < 0

    def local(pt):
        return center + axis * (pt.conjugate() if mirror else pt)

    curves = list(flat_lap_curves(p, small.MathCurve.Radius))
    inner, outer = curves[0][0][0], curves[-1][0][-1]
    angle = abs(math.atan2((end/axis).imag, (end/axis).real))
    far = angle + min(.03, angle/2)
    turn = far - math.atan2(outer.imag, outer.real)
    border = [outer, outer*(1+1j*math.tan(turn)),
              abs(inner)*complex(math.cos(far), math.sin(far)), inner]
    return [([local(z) for z in poles], w) for poles, w in curves], list(map(local, border))


def _trim(com, obj, curves, border):
    def array(seq):
        return com.client.VARIANT(com.pc.VT_ARRAY | com.pc.VT_R8, seq)

    with _sketch(com, obj) as (_, geo):
        checked(geo.Nurbses.Count == len(curves) == 3 and geo.LineSegments.Count == 3,
                "Состав эскиза подрезки")
        for i, (poles, weights) in enumerate(curves):
            spline = com.query(geo.Nurbses.Item(i), "INurbs")
            xy = [v for z in poles for v in (z.real, z.imag)]
            order = len(poles)
            knots = [0.]*order + [1.]*order
            checked(spline.SetNurbsParams(array(xy), array(weights), array(knots), order, False)
                    and spline.Update(), "Изменение подрезки")
        for i, (a, b) in enumerate(zip(border, border[1:])):
            line = com.query(geo.LineSegments.Item(i), "ILineSegment")
            target = a.real, a.imag, b.real, b.imag
            if math.dist((line.X1, line.Y1, line.X2, line.Y2), target) < 1e-8:
                continue
            line.X1, line.Y1, line.X2, line.Y2 = target
            checked(line.Update(), "Замыкание выреза")


def _body(com, part, snapshot):
    # A failed downstream hole also makes the root invalid (V06, error 54).
    # inspect_tree already verified each owned operation separately.
    root = com.query(part, "IFeature7")
    checked(root.Valid or any(f in snapshot.foreign for f in snapshot.issues),
            "Состояние детали")
    bodies = root.ResultBodies
    if not isinstance(bodies, (tuple, list)):
        bodies = () if bodies is None else (bodies,)
    checked(len(bodies) == 1 and com.query(bodies[0], "IBody7").IsSolid,
            "Единственное твёрдое тело конуса")
    return root


def _verify(com, session, record, part, params, p, flat):
    result = rebuild_and_inspect(session, record)
    _body(com, part, result)
    measured = measure_cone(session.document, result, record)
    checked(measured.complete and abs(measured.L - p.lap) <= .001, "Нахлёст после подрезки")
    for cycle in range(2):
        session.assert_current()
        params.Unfold = True
        checked(params.Unfold, "Развёртка")
        check_flat(com, _body(com, part, result), 4, p)
        if cycle == 0 or not flat:
            params.Unfold = False
            checked(not params.Unfold, "Возврат к согнутой детали")
            _body(com, part, result)
    result = rebuild_and_inspect(session, record)
    _body(com, part, result)
    return result


def change(session, snapshot, p, flat, mark):
    com = WindowsCom()
    q = com.query
    doc = session.document
    native = q(doc, "IKompasDocument3D")
    history = q(doc, "IKompasDocument3D1")
    part = native.TopPart
    params = q(part, "ISheetMetalContainer").SheetMetalBendUnfoldParameters
    roles = snapshot.tree.roles
    session.assert_current()
    if params.Unfold:
        params.Unfold = False
        checked(not params.Unfold, "Сворачивание исходной детали")
        mark()
    if _profile(com, roles["profile"], p):
        mark()
    session.assert_current()
    body = q(roles["shell"], "ISheetMetalBody")
    ruled = q(body, "ISheetMetalRuledShell")
    angle = math.degrees(math.atan(p.k))
    if any(abs(x-y) > 1e-9 for x, y in ((body.Depth(True), p.height),
                                       (body.Thickness, p.thickness),
                                       (ruled.DraftValue(True), angle))):
        body.SetDepth(True, p.height)
        ruled.SetDraftValue(True, angle)
        body.Thickness = p.thickness
        checked(q(body, "IModelObject").Update(), "Изменение обечайки")
        mark()
    session.assert_current()
    original = history.RollBackFeature
    try:
        history.RollBackFeature = q(roles["trimSketch"], "IFeature7")
        lip, transition = _lip(com, part, p)
        curves, border = _contour(com, q(roles["trimSketch"], "ISketch"), lip, transition, p)
    finally:
        history.RollBackFeature = original
    session.assert_current()
    _trim(com, roles["trimSketch"], curves, border)
    mark()
    return _verify(com, session, snapshot.record, part, params, p, flat)
