"""Native cut of the rolled and trimmed cone in a rotated axial sketch."""
from dataclasses import replace
import math
from types import SimpleNamespace

import ruled_lap_v24 as cad
from geometry import shell_profile
from razvertka.kompas_v24.profile import sketch_arcs
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ..cone_02.edit import _body, change_shell
from ..cone_02.roles import _items, cone_roles
from ..cylinder_02.model import apply_cut, project_contour
from .geometry import flat_base, flat_section, rim_error
from .reader import check_contact, cut_curves


def _section(com, context, part, p, roles, original):
    q = com.query
    original_points = None
    if context.before:
        # At cardinal rotations v24 can switch the sketch axes. Identify the
        # old segments in their own frame before projecting the new contour.
        sketch = q(roles["sectionSketch"], "ISketch")
        original_points = project_contour(sketch, original.contour())
        plane = q(roles["sectionPlane"], "IPlane3DByAngle")
    else:
        planes = q(part, "IAuxiliaryGeomContainer").Planes3D
        plane = q(planes.Add(15), "IPlane3DByAngle")
        plane.BasePlane = part.DefaultObject(2)
        plane.BaseLine = part.DefaultObject(73)
        plane.Name = "Положение среза относительно шва"
        roles["sectionPlane"] = q(plane, "IModelObject")
    plane.Direction = True
    plane.Angle = (-p.seam) % 360.
    cad.checked(plane.Update() and plane.Valid, "Поворот плоскости среза конуса")
    if context.before:
        context.mark()
    context.session.assert_current()
    apply_cut(com, context, part, p, roles, "section", plane, p.contour(), p.cut_name,
              original_points=original_points)


def _check_cut(com, roles, p):
    faces = cad.model_objects(com, com.query(roles["sectionCut"], "IFeature7"), 6, "IFace")
    cad.checked(all(f.IsPlanar for f in faces), "Плоские грани среза конуса")
    check_section_faces(p, ((cad.coords(f.GetPoint(.5, .5)), cad.coords(f.GetNormal(.5, .5)))
                            for f in faces))


def check_section_faces(p, samples):
    sides = {p.face_side(point, normal) for point, normal in samples}
    cad.checked(sides == p.face_sides, "Не найдены все грани среза конуса")


def check_flat_stations(p, on_cut, on_base):
    arc = math.tau-2*math.atan(p.shell.q)
    for theta in (0., *p.crest_angles(), arc):
        cad.checked(on_cut(flat_section(p, theta)), "Концы и стыки линии среза в развёртке")
    if len(p.face_sides) > 1:
        for i in range(41):
            cad.checked(on_base(flat_base(p, arc*i/40)), "Дуга основания в развёртке")


def check_boundaries(com, face, p, curves):
    # A point inside an oversized face has zero face distance as well.
    arcs = []
    if len(p.face_sides) > 1:
        for raw in _items(face.LimitingEdges):
            edge = com.query(raw, "IEdge")
            if edge.IsArc:
                arcs.append(edge.MathCurve)
    check_flat_stations(p, lambda pt: any(0 <= c.GetDistanceToPoint(*pt) <= .001 for c in curves),
                        lambda pt: any(0 <= c.GetDistanceToPoint(*pt) <= .001 for c in arcs))


def _check_flat(com, root, p, cut):
    shell = p.shell
    cad.check_flat(com, root, 4, shell)
    # Identify the main outer panel by its normal and the fixed base point.
    faces = cad.model_objects(com, root, 6, "IFace")
    outer = []
    for f in faces:
        if f.IsPlanar:
            x, _, z = cad.coords(f.GetNormal(.5, .5))
            if (x+shell.k*z)/shell.s > .999999 and 0 <= f.GetDistanceToPoint(p.diameter/2, 0., 0.) <= .001:
                outer.append(f)
    cad.checked(len(outer) == 1, "Основная стенка в развёртке")
    curves = tuple(cut_curves(com, outer[0], cut))
    check_boundaries(com, outer[0], p, curves)
    # v24 approximates this edge when it unrolls the body. Report the
    # observed deviation separately from solid contact and sheet thickness.
    largest = 0.
    for curve in curves:
        lo, hi = curve.ParamMin, curve.ParamMax
        for i in range(401):
            pt = cad.coords(curve.GetPoint(lo+(hi-lo)*i/400))
            error = rim_error(p, pt)
            cad.checked(math.isfinite(error), "Измерение кривой среза")
            largest = max(largest, error)
    return largest


def build(context, p, roles):
    session = context.session
    session.assert_current()
    original = None
    if context.before:
        old = context.before.measurement
        original = context.before.element.prepare(
            dict(basis=old.basis, **{key: getattr(old, key) for key in context.before.element.dimensions})
        ).geometry
        p = replace(p, extra=old.stock-original.stock)
        com, part, unfold = change_shell(session, context.before, p.shell, context.mark)
    else:
        com = cad.WindowsCom()
        factory = SimpleNamespace(Documents=SimpleNamespace(Add=lambda *_: context.create_part()))
        cad.build(factory, com, sketch_arcs(shell_profile(p.shell)), None, "contact",
                  p=p.shell, native_flat=False)
        session.assert_current()
        part = com.query(session.document, "IKompasDocument3D").TopPart
        roles = cone_roles(session.document)
        unfold = com.query(part, "ISheetMetalContainer").SheetMetalBendUnfoldParameters
    session.assert_current()
    _section(com, context, part, p, roles, original)
    session.assert_current()
    snapshot = rebuild_and_inspect(session, context.before.record) if context.before else None

    def body():
        return _body(com, part, snapshot) if snapshot else cad.check_bodies(com, part)

    _check_cut(com, roles, p)
    faces = cad.model_objects(com, body(), 6, "IFace")
    check_contact(com, [f for f in faces if f.IsCone], p, roles["sectionCut"].Reference)
    shell = p.shell
    mid = p.low/2
    anchor = (shell.R(mid)-shell.radial_step()/2, 0., mid)
    fixed = [f for f in faces if f.IsPlanar and 0 <= f.GetDistanceToPoint(*anchor) <= .001]
    cad.checked(len(fixed) == 1, "Неподвижная грань у продольного шва")
    unfold.FixedFaces = fixed[0]
    cad.checked(unfold.UpdateParam() and unfold.IsCreated, "Параметры развёртки")
    deviation = 0.
    for cycle in range(2):
        session.assert_current()
        unfold.Unfold = True
        cad.checked(unfold.Unfold, "Развёртка конуса с косым срезом")
        deviation = max(deviation, _check_flat(com, body(), p, roles["sectionCut"].Reference))
        if cycle == 0 or not context.flat:
            unfold.Unfold = False
            cad.checked(not unfold.Unfold, "Возврат к конусу")
            body()
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    else:
        doc = session.document
        com.fit(doc, com.query(doc, "IKompasDocument3D"), context.flat, shell)
    value = f"{deviation:.4f}".replace(".", ",")
    context.notice = ("На основной стенке штатной развёртки максимальное отклонение "
                      f"среза от расчёта в проверенных точках — {value} мм.")
    return roles
