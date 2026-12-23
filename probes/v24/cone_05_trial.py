"""ID 215. Verify the finished part and its native unfold.

Run only with GUI permission in an empty v24 session. Never register this
trial as an element. --prototype reproduces the rejected four-arc loft.
"""
from pathlib import Path
from uuid import uuid4
import math

import ruled_lap_v24 as cad
from razvertka.elements.cone_05.geometry import EccentricCone
from razvertka.elements.cone_05.profile import SectionArc, profiles, read_sections
from razvertka.kompas_v24.profile import sketch_arcs
from razvertka.kompas_v24.session import Launch, connect


def check_strip(p, faces):
    """Require simultaneous contact on the same pair, including both ends."""
    mid = p.contact(p.height/2, .5)
    pair = sorted(faces, key=lambda f: f.GetDistanceToPoint(*mid))[:2]
    cad.checked(len(pair) == 2 and pair[0] is not pair[1], "Две поверхности контакта")
    largest = 0.
    for i in range(41):
        for f in (.01, .5, .99):
            point = p.contact(p.height*(i/40), f)
            for face in pair:
                error = face.GetDistanceToPoint(*point)
                cad.checked(0 <= error <= .001,
                            f"Контакт при z = {point[2]:.6f}, доля L = {f}, отклонение {error:.6g}")
                largest = max(largest,error)
    return largest


def read_wire(com, sketch):
    edges = cad.model_objects(com, com.query(sketch, "IFeature7"), 7, "IEdge")
    cad.checked(all(e.IsSketchEdge and e.IsArc for e in edges), "Дуги профиля 215")
    return [SectionArc(cad.coords(e.MathCurve.GetCentre()), e.MathCurve.Radius, e.GetLength(1),
                       tuple(cad.coords(e.GetPoint(end)) for end in (True,False)))
            for e in edges]


def prototype(session, p, path):
    lower, upper = profiles(p)
    com = cad.WindowsCom()
    q = com.query
    doc = session.create_part()
    part = q(doc, "IKompasDocument3D").TopPart
    geo = q(part, "IModelContainer")
    xy = part.DefaultObject(1)
    base = cad.sketch_profile(com, geo, xy, sketch_arcs(lower), "Профиль основания")
    plane = q(q(part, "IAuxiliaryGeomContainer").Planes3D.Add(14), "IPlane3DByOffset")
    plane.BasePlane, plane.Direction, plane.Offset = xy, True, p.height
    cad.checked(plane.Update() and plane.Valid, "Плоскость малого торца")
    top = cad.sketch_profile(com, geo, plane, sketch_arcs(upper), "Смещённый профиль")
    measured = read_sections(read_wire(com,base), read_wire(com,top))
    expected = dict(D=p.bottom, d=p.top, H=p.height, X=p.offset, B=p.seam)
    print("sections", measured)
    cad.checked(all(abs(measured[k]-v) <= 1e-6 for k,v in expected.items()),
                "Размеры двух эскизов")
    session.assert_current()
    container = q(part, "ISheetMetalContainer")
    sm = q(container.SheetMetalLinearRuledShells.Add(), "ISheetMetalBody")
    sm.Sketch, sm.OperationResult = base, 1
    sm.Thickness, sm.ThicknessDirection = p.thickness, True
    sm.UnfoldType, sm.BendCoefficient = 0, .5
    shell = q(sm, "ISheetMetalRuledShell")
    shell.RuledBorder, shell.UseSegmentation = 1, False
    loft = q(sm, "ISheetMetalLinearRuledShell")
    loft.Sketch2, loft.AutoSegmentation = top, False
    obj = q(sm, "IModelObject")
    obj.Name = "Проба 215 — до подрезки нахлёста"
    updated = obj.Update()
    print("loft", updated, obj.Valid, q(sm,"IFeature7").ObjectError)
    cad.checked(updated and obj.Valid, "Обечайка по двум профилям")
    body = cad.check_bodies(com,sm)
    faces = cad.model_objects(com, body, 6, "IFace")
    print("faces", len(faces), "planar", sum(bool(f.IsPlanar) for f in faces))
    curved = [f for f in faces if not f.IsPlanar]
    print("contact error", check_strip(p,curved))
    # A longitudinal end contains the seam generator and the inward normal.
    nx,ny = math.cos(p.b), math.sin(p.b)
    nz = p.k-p.u*nx
    shift = p.thickness/(2*math.hypot(1.,nz))
    anchor = tuple(x-shift*n for x,n in zip(p.contact(p.height/2,0.), (nx,ny,nz)))
    fixed = [f for f in faces if f.IsPlanar and 0 <= f.GetDistanceToPoint(*anchor) <= .001]
    cad.checked(len(fixed)==1, "Плоская грань начала шва")
    session.assert_current()
    params = container.SheetMetalBendUnfoldParameters
    params.FixedFaces = fixed[0]
    cad.checked(params.UpdateParam() and params.IsCreated, "Параметры развёртки 215")
    for _ in range(2):
        session.assert_current()
        params.Unfold = True
        try:
            cad.checked(params.Unfold, "Штатное разгибание 215")
            cad.check_flat(com, cad.check_bodies(com,sm), 4, p)
        finally:
            session.assert_current()
            params.Unfold = False
        cad.checked(not params.Unfold, "Возврат к объёму")
        faces = cad.model_objects(com, cad.check_bodies(com,sm), 6, "IFace")
        print("refolded", check_strip(p, [f for f in faces if not f.IsPlanar]))
    session.assert_current()
    cad.checked(not path.exists(), "Новый файл")
    doc.SaveAs(str(path))
    cad.checked(path.is_file() and Path(doc.PathName)==path, "Сохранение пробы 215")


def trial(session, p, path):
    from razvertka import workflow
    from razvertka.elements.cone_05.reader import spans_on_lip

    inputs = dict(basis="outer", D=p.bottom, d=p.top, H=p.height,
                  X=p.offset, B=p.seam, s=p.thickness, L=p.lap)
    result = workflow.create(session, "cone.05", inputs, False)
    cad.checked(result.measurement.complete and len(result.roles)==8, "Размеры и связи")
    com = cad.WindowsCom()
    root = com.query(result.tree.roles["shell"].Part, "IFeature7")
    spans = spans_on_lip(com, cad.model_objects(com, root, 6, "IFace"), p)
    widths = [w for row in spans for _,w,_ in row]
    gap = max(abs(g) for row in spans for _,_,g in row)
    print(f"L = {min(widths):.7f}…{max(widths):.7f} мм, отклонение по радиусу до {gap:.7f} мм")
    print(result.notice)
    session.assert_current()
    cad.checked(not path.exists() and not session.document.PathName, "Новая деталь")
    session.document.SaveAs(str(path))
    session.assert_current()
    cad.checked(path.is_file() and Path(session.document.PathName)==path, "Файл детали")


def main():
    import argparse
    import win32process

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offset", type=float, default=60.)
    parser.add_argument("--seam", type=float, default=45.)
    parser.add_argument("--prototype", action="store_true")
    args = parser.parse_args()
    p = EccentricCone(offset=args.offset, seam=args.seam)
    app = cad.WindowsCom().attach()
    cad.checked(app.GetSystemVersion()[1]==24 and app.Documents.Count==0,
                "Требуется КОМПАС v24 без открытых документов")
    hwnd = app.MainWindowHandle
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    request = Launch("create",pid,hwnd,0,uuid4(),0)
    folder = Path(__file__).resolve().parents[2]/"build"/"stage1"/"runs"/f"K5-{request.nonce.hex[:8]}"
    folder.mkdir(parents=True)
    path = folder/("untrimmed-215.m3d" if args.prototype else "cone-05.m3d")
    print(path)
    with connect(request) as session:
        try:
            run = prototype if args.prototype else trial
            run(session,p,path)
        finally:
            doc = session.document
            if doc is not None:
                session.assert_current()
                if not doc.PathName or Path(doc.PathName)==path:
                    doc.Close(0)


if __name__ == "__main__":
    main()
