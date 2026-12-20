"""Separate ID 211 experiment. Run only with an empty KOMPAS v24 session.

python -m probes.v24.apex_trial
The saved volume is a diagnostic model, not an editable plugin element.
"""
import json
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import ruled_lap_v24 as cad
from geometry import shell_profile
from razvertka.kompas_v24.profile import edit_sketch, sketch_arcs
from razvertka.kompas_v24.session import Launch, connect
from .apex import ApexStudy, assess_flat, taper_curves


CASES = (ApexStudy(), ApexStudy(angle=45, height=280, thickness=1.5,
                                lap=4, stop_diameter=24, runout=18))


def measure_runout(com, faces, p, study):
    cones = sorted((f for f in faces if f.IsCone), key=lambda f: f.GetArea(0))
    cad.checked(len(cones) == 8, "Поверхности листовой части")
    wall = cones[-1]

    def contact(z, fraction):
        r = p.R(z)
        angle = fraction*study.width(z)/r
        return r*math.cos(angle), r*math.sin(angle), z

    lip = min(cones[:-1], key=lambda f: f.GetDistanceToPoint(*contact(0, .5)))
    points, spans = [], []
    for edge in cad.edges(com, lip):
        if edge.IsArc or edge.IsStraight:
            continue
        piece = cad.seam_points(edge.MathCurve, p.height)
        if piece:
            levels = [pt[2] for pt in piece]
            spans.append((min(levels), max(levels)))
            points.extend(piece)
    end = 0.
    for lo, hi in sorted(spans):
        cad.checked(abs(end-lo) <= .001, "Непрерывность кромки")
        end = hi
    cad.checked(points and abs(end-p.height) <= .001, "Конец кромки")
    radial = max(abs(math.hypot(x, y)-p.R(z)) for x, y, z in points)
    width = max(abs(math.atan2(y, x)*p.R(z)-study.width(z)) for x, y, z in points)
    errors = []
    start = study.stop-study.runout
    for i in range(101):
        z = start*i/50 if i <= 50 else start+study.runout*(i-50)/50
        for fraction in (.1, .5, .9):
            errors.extend(f.GetDistanceToPoint(*contact(z, fraction)) for f in (wall, lip))
    cad.checked(0 <= min(errors) and max(width, radial, max(errors)) <= .001,
                "Проверка окончания шва")
    return dict(samples=len(points), width_error=width, radius_error=radial,
                contact_error=max(errors), end=end)


def add_apex(com, part, study):
    q = com.query
    geo = q(part, "IModelContainer")
    sketch = q(geo.Sketchs.Add(), "ISketch")
    sketch.Plane = part.DefaultObject(2)
    sketch.Name = "Сечение вершины"
    cad.checked(sketch.Update(), "Плоскость ZX")
    radius, z = study.stop_diameter/2, study.stop
    profile = [(radius-study.shell.radial_step(), z), (0., study.apex_z),
               (study.tip/2, study.height), (radius, z)]
    points = []
    for x, z in profile:
        ok, u, v = sketch.GetPointProjectionToXY(x, 0., z)
        cad.checked(ok, "Проекция сечения")
        points.append((u, v))
    with edit_sketch(com, sketch) as (_, drawing):
        for a, b in zip(points, points[1:]+points[:1]):
            line = drawing.LineSegments.Add()
            line.X1, line.Y1, line.X2, line.Y2 = *a, *b
            line.Style = 1
            cad.checked(line.Update(), "Сечение вершины")
    op = q(geo.Rotateds.Add(28), "IRotated")
    op.Name = "ОПЫТ — вершина вращением, только для объёмной модели"
    op.Profile, op.Axis = sketch, part.DefaultObject(73)
    op.Direction = 0
    op.SetRotatedType(True, 0)
    op.SetAngle(True, 360.)
    cad.checked(op.Update() and op.Valid, "Соединение с вершиной")


def vertices(com, root):
    return [cad.coords(v.GetPoint()) for v in cad.model_objects(com, root, 8, "IVertex")
            if v.IsTopologyVertex]


def check_volume(com, part, study):
    points = vertices(com, cad.check_bodies(com, part))
    radius, z = min((math.hypot(x, y), z) for x, y, z in points)
    high = max(pt[2] for pt in points)
    cad.checked(max(radius, abs(z-study.apex_z), abs(high-study.height)) < 1e-6,
                "Вершина на оси")
    return dict(inner_radius=radius, inner_z=z, outer_z=high)


def try_unfold(com, part, study):
    params = com.query(part, "ISheetMetalContainer").SheetMetalBendUnfoldParameters
    try:
        params.Unfold = True
        root = com.query(part, "IFeature7")
        faces = cad.model_objects(com, root, 6, "IFace")
        base = max(faces, key=lambda f: f.GetArea(0))
        normal = cad.coords(base.GetNormal(.5, .5))
        levels = [sum(x*y for x, y in zip(pt, normal)) for pt in vertices(com, root)]
        return dict(flag=params.Unfold, valid=root.Valid, span=max(levels)-min(levels),
                    planar=base.IsPlanar and assess_flat(params.Unfold, root.Valid, levels,
                                                        study.thickness))
    finally:
        params.Unfold = False
        cad.checked(not params.Unfold, "Возврат к объёму")
        check_volume(com, part, study)


def trial(session, com, study, folder):
    report = dict(input=vars(study), stop=study.stop, minimum=study.minimum)
    p = study.shell
    factory = SimpleNamespace(Documents=SimpleNamespace(Add=lambda *_: session.create_part()))

    def verify(com, faces, params):
        report["seam"] = measure_runout(com, faces, params, study)

    # The production macro's trim and verification functions assume constant
    # width. Substitute both only in this single-purpose probe process.
    with patch.object(cad, "flat_lap_curves", lambda _, rho: taper_curves(study, rho)), \
            patch.object(cad, "check_seam", verify):
        cad.build(factory, com, sketch_arcs(shell_profile(p)), None, "contact",
                  p=p, check_unfold=True)
    session.assert_current()
    doc = session.document
    native = com.query(doc, "IKompasDocument3D")
    part = native.TopPart
    add_apex(com, part, study)
    report["volume"] = check_volume(com, part, study)
    com.fit(doc, native, False, p)
    session.assert_current()
    path = folder / "apex-study.m3d"
    if path.exists() or doc.PathName:
        raise FileExistsError(path)
    doc.SaveAs(str(path))
    cad.checked(path.is_file() and Path(doc.PathName) == path, "Сохранение образца")
    session.assert_current()
    report["unfold"] = try_unfold(com, part, study)
    return report


def main(index=0):
    import win32process

    com = cad.WindowsCom()
    app = com.attach()
    cad.checked(app.GetSystemVersion()[1] == 24 and app.Documents.Count == 0,
                "Для опыта нужен КОМПАС v24 без открытых документов")
    hwnd = app.MainWindowHandle
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    request = Launch("create", pid, hwnd, 0, uuid4(), 0)
    folder = Path(__file__).resolve().parents[2]/"build"/"stage1"/"runs"/f"K1-{request.nonce.hex[:8]}"
    folder.mkdir(parents=True)
    print(folder)
    with connect(request) as session:
        try:
            report = trial(session, com, CASES[index], folder)
            result = json.dumps(report, indent=2)
            (folder/"study.json").write_text(result, encoding="utf-8")
            print(result)
        finally:
            doc = session.document
            if doc is not None:
                session.assert_current()
                if not doc.PathName or Path(doc.PathName) == folder/"apex-study.m3d":
                    doc.Close(0)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=int, choices=(1, 2), default=1)
    main(parser.parse_args().case-1)
