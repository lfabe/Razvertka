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


def _section(com, context, part, p, roles, original, *, two_rims=False):
    q = com.query
    original_points = {}
    cuts = [("section", p.contour(), p.cut_name)]
    if two_rims:
        # v24 fails to unfold a single retaining extrusion across both
        # ends when the seam is rotated (error 54). Share only the plane.
        cuts.append(("lower", p.contour(False), "Нижний торец наклонного конуса"))
    if context.before:
        # At cardinal rotations v24 can switch the sketch axes. Identify the
        # old segments in their own frame before projecting the new contour.
        for prefix, _, _ in cuts:
            sketch = q(roles[prefix+"Sketch"], "ISketch")
            contour = original.contour() if prefix == "section" else original.contour(False)
            original_points[prefix] = project_contour(sketch, contour)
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
    for prefix, contour, name in cuts:
        context.session.assert_current()
        apply_cut(com, context, part, p, roles, prefix, plane, contour, name,
                  original_points=original_points.get(prefix), allow_horizontal=two_rims and len(contour)==4)


def _check_cut(com, roles, p):
    for key in ("sectionCut", "lowerCut"):
        if key not in roles:
            continue
        faces = cad.model_objects(com, com.query(roles[key], "IFeature7"), 6, "IFace")
        cad.checked(all(f.IsPlanar for f in faces), "Плоские грани среза конуса")
        samples = ((cad.coords(f.GetPoint(.5, .5)), cad.coords(f.GetNormal(.5, .5))) for f in faces)
        if "lowerCut" in roles:
            cad.checked({p.face_side(*sample) for sample in samples} == {int(key == "sectionCut")},
                        "Положение торца наклонного конуса")
        else:
            check_section_faces(p, samples)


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


def build(context, p, roles, *, two_rims=False, verify_contact=check_contact, verify_flat=_check_flat):
    session = context.session
    session.assert_current()
    original = None
    if context.before:
        old = context.before.measurement
        original = context.before.element.prepare(
            dict(basis=old.basis, **{key: getattr(old, key) for key in context.before.element.dimensions})
        ).geometry
        if two_rims:
            original = replace(original, shift=old.shift)
            p = replace(p, shift=old.shift)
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
    _section(com, context, part, p, roles, original, two_rims=two_rims)
    session.assert_current()
    snapshot = rebuild_and_inspect(session, context.before.record) if context.before else None

    def body():
        return _body(com, part, snapshot) if snapshot else cad.check_bodies(com, part)

    _check_cut(com, roles, p)
    faces = cad.model_objects(com, body(), 6, "IFace")
    cut = roles["sectionCut"].Reference
    if two_rims:
        cut = (roles["lowerCut"].Reference, cut)
    verify_contact(com, [f for f in faces if f.IsCone], p, cut)
    shell = p.shell
    mid = (sum(p.boundary(end, 0.)[2] for end in (False, True))/2 if two_rims else p.low/2)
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
        deviation = max(deviation, verify_flat(com, body(), p, cut))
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
