"""Native cut of the rolled and trimmed cone in a rotated axial sketch."""
from dataclasses import replace
import math
from types import SimpleNamespace

import ruled_lap_v24 as cad
from geometry import shell_profile
from razvertka.kompas_v24.profile import sketch_arcs
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ..cone_02.edit import _body, change_shell
from ..cone_02.roles import cone_roles
from ..cylinder_02.model import apply_cut
from .geometry import flat_section, rim_error
from .reader import check_contact, cut_curves


def _section(com, context, part, p, roles):
    q = com.query
    if context.before:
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
    apply_cut(com, context, part, p, roles, "section", plane, p.contour(), "Косой срез конуса")


def _check_cut(com, roles, p):
    faces = cad.model_objects(com, com.query(roles["sectionCut"], "IFeature7"), 6, "IFace")
    dx, dy = p.direction
    for face in faces:
        x, y, z = cad.coords(face.GetPoint(.5, .5))
        nx, ny, nz = cad.coords(face.GetNormal(.5, .5))
        cad.checked(face.IsPlanar and abs(z-p.plane(x, y)) <= .001 and
                    math.hypot(nx+nz*dx*p.slope, ny+nz*dy*p.slope) < 1e-6,
                    "Положение косого среза конуса")
    cad.checked(faces, "Поверхности среза конуса")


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
    arc = math.tau-2*math.atan(shell.q)
    for theta in (0., arc):
        point = flat_section(p, theta)
        cad.checked(any(0 <= c.GetDistanceToPoint(*point) <= .001 for c in curves),
                    "Концы линии среза в развёртке")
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
    _section(com, context, part, p, roles)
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
