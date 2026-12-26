"""Create or edit the two native operations of an untrimmed cylindrical shell."""
import math

from razvertka.kompas_v24.profile import edit_sketch, sketch_arcs, update_arcs
from razvertka.kompas_v24.tree import rebuild_and_inspect
from ruled_lap_v24 import (WindowsCom, check_bodies, check_flat, checked, coords,
                           model_objects, seam_face, sketch_profile)
from .reader import TOL


def check_contact(faces, p):
    radius = p.diameter / 2
    cylinders = [f for f in faces if f.IsCylinder]

    def at(angle, z):
        point = radius*math.cos(angle), radius*math.sin(angle), z
        return {i for i, face in enumerate(cylinders)
                if 0 <= face.GetDistanceToPoint(*point) <= TOL}

    # Identify the two distinct faces at the middle, then follow the same
    # pair all the way to each rim. The lip must end at the requested width.
    sweep = p.lap / radius
    pair = at(sweep/2, p.height/2)
    checked(len(pair) == 2, "Две поверхности контакта цилиндра")
    for i in range(41):
        z = p.height*i/40
        for fraction in (.01, .5, .99, 1.):
            checked(pair <= at(sweep*fraction, z), "Контакт по всей высоте шва")
        checked(len(pair & at(sweep + 3*TOL/radius, z)) == 1, "Конец нахлёста цилиндра")


def check_blank(com, part, p):
    # With the longitudinal face fixed, X is thickness, Y is developed
    # length and Z is height. Use actual solid vertices, excluding sketches.
    feature = com.query(part, "IFeature7")
    check_flat(com, feature, 4, p)
    vertices = [coords(v.GetPoint()) for v in model_objects(com, feature, 8, "IVertex")
                if v.IsTopologyVertex]
    spans = [max(axis)-min(axis) for axis in zip(*vertices)]
    checked(len(spans) == 3 and all(abs(x-y) <= TOL for x, y in
            zip(spans, (p.thickness, p.blank_length, p.height))),
            "Длина, высота или толщина развёртки цилиндра")


def create_shell(com, part, container, p, plane=None):
    q = com.query
    if plane is None:
        plane = part.DefaultObject(1)
    sketch = sketch_profile(com, q(part, "IModelContainer"), plane,
                            sketch_arcs(p.profile()), "Профиль цилиндра")
    return ruled_body(com, container, p, sketch, "Цилиндр с нахлёстом")


def ruled_body(com, container, p, sketch, title):
    q = com.query
    body = q(container.SheetMetalRuledShells.Add(), "ISheetMetalBody")
    shell = q(body, "ISheetMetalRuledShell")
    model = q(body, "IModelObject")
    model.Name = title
    body.Sketch = sketch
    body.OperationResult = 1
    body.Thickness, body.ThicknessDirection = p.thickness, True
    body.UnfoldType, body.BendCoefficient = 0, .5
    shell.RuledBorder, shell.UseSegmentation = 1, False
    body.SetDepth(True, p.stock)
    shell.SetDraftValue(True, 0.)
    shell.SetDraftOutward(True, True)
    shell.KeepRadius = False
    checked(model.Update(), "Построение листовой обечайки")
    return {"profile": q(sketch, "IModelObject"), "shell": model}


def fold_shell(context, unfold):
    if unfold.Unfold:
        unfold.Unfold = False
        checked(not unfold.Unfold, "Сворачивание обечайки")
        context.mark()


def change_shell(com, context, p, roles, unfold):
    fold_shell(context, unfold)
    with edit_sketch(com, roles["profile"]) as (_, geo):
        update_arcs(com, geo, p.profile(), context.mark)
    # Even for a revision-only change, EndEdit anchors the undo group.
    context.mark()
    update_stock(com, context, p, roles)


def update_stock(com, context, p, roles):
    context.session.assert_current()
    body = com.query(roles["shell"], "ISheetMetalBody")
    if abs(body.Depth(True)-p.stock) > 1e-9 or abs(body.Thickness-p.thickness) > 1e-9:
        body.SetDepth(True, p.stock)
        body.Thickness = p.thickness
        checked(roles["shell"].Update(), "Изменение листовой обечайки")


def build(context, p, roles):
    com = WindowsCom()
    session = context.session
    session.assert_current()
    doc = session.document if roles else context.create_part()
    native = com.query(doc, "IKompasDocument3D")
    part = native.TopPart
    container = com.query(part, "ISheetMetalContainer")
    if not roles:
        roles = create_shell(com, part, container, p)
    unfold = container.SheetMetalBendUnfoldParameters
    if context.before:
        change_shell(com, context, p, roles, unfold)
        rebuild_and_inspect(context.session, context.before.record)
    session.assert_current()
    feature = check_bodies(com, roles["shell"])
    faces = model_objects(com, feature, 6, "IFace")
    check_contact(faces, p)
    if not context.before:
        unfold.FixedFaces = seam_face(faces, p)
        checked(unfold.UpdateParam() and unfold.IsCreated, "Параметры развёртки цилиндра")
    for cycle in range(2):
        session.assert_current()
        unfold.Unfold = True
        checked(unfold.Unfold, "Развёртка цилиндра")
        check_blank(com, part, p)
        if cycle == 0 or not context.flat:
            unfold.Unfold = False
            checked(not unfold.Unfold, "Сворачивание цилиндра")
            check_bodies(com, roles["shell"])
    if context.before:
        rebuild_and_inspect(session, context.before.record)
    else:
        com.fit(doc, native, context.flat, p)
    return roles
