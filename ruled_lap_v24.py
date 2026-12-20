# -*- coding: utf-8 -*-
"""КОМПАС-3D V24. Листовая обечайка с нахлёстом и штатной развёрткой."""
import argparse
import math
import sys
import traceback
from pathlib import Path
from numbers import Real
from geometry import Parameters, flat_lap_curves

API7_LIBID = "{69AC2981-37C0-4379-84FD-5DD2F3C0A520}"
DEFAULT = Parameters()

def checked(value, label):
    if not value:
        raise RuntimeError(f"{label}: КОМПАС вернул отказ.")

def sketch_profile(com, container, plane, arcs, label):
    q = com.query
    sketch = q(container.Sketchs.Add(), "ISketch")
    model = q(sketch, "IModelObject")
    model.Name = label
    sketch.Plane = plane
    checked(model.Update(), "Создание эскиза " + label)
    raw = sketch.BeginEdit()
    try:
        frag = q(raw, "IKompasDocument2D")
        view = frag.ViewsAndLayersManager.Views.ActiveView
        container2d = q(view, "IDrawingContainer")
        for i, spec in enumerate(arcs, 1):
            arc = q(container2d.Arcs.Add(), "IArc")
            arc.Xc, arc.Yc, arc.Radius = float(spec.cx), float(spec.cy), float(spec.radius)
            arc.Angle1 = math.degrees(spec.a) % 360
            arc.Angle2 = math.degrees(spec.b) % 360
            arc.Direction = spec.b < spec.a  # КОМПАС: True по часовой стрелке.
            arc.Style = 1
            checked(q(arc, "IDrawingObject").Update(), f"{label}, дуга {i}")
            a, b = (arc.X1, arc.Y1), (arc.X2, arc.Y2)
            expected = [(spec.cx+spec.radius*math.cos(t), spec.cy+spec.radius*math.sin(t))
                        for t in (spec.a, spec.b)]
            if max(math.dist(p,e) for p,e in zip((a,b),expected)) > 0.001:
                raise RuntimeError(f"{label}, дуга {i}: концы дуги после записи не совпали.")
    except Exception:
        try:
            sketch.EndEdit()
        except Exception as cleanup:
            print(f"Дополнительная ошибка завершения эскиза: {cleanup}",file=sys.stderr)
        raise
    checked(sketch.EndEdit(), f"Завершение эскиза {label}")
    return sketch

def check_bodies(com, op):
    feat = com.query(op, "IFeature7")
    checked(feat.Valid, "Контроль операции")
    bodies = feat.ResultBodies
    if not isinstance(bodies,(list,tuple)):
        bodies = () if bodies is None else (bodies,)
    if len(bodies) != 1 or not com.query(bodies[0], "IBody7").IsSolid:
        raise RuntimeError("Операция не дала ровно одно твёрдое тело.")
    return feat

def validate_box(box, p):
    x0, y0, z0, x1, y1, z1 = box
    radius = p.R(0)
    if (abs(z0) > .1 or abs(z1-p.height) > .1 or abs(x0+radius) > .1
            or not radius < x1 <= radius+p.radial_step(.2)+.1):
        raise RuntimeError(f"Неожиданный габарит {box}. Проверьте профили, кромки и толщину.")
    return box

def model_objects(com, feat, kind, interface):
    raw = feat.ModelObjects(kind)
    checked(raw is not None, "Нет объектов " + interface)
    items = raw if isinstance(raw, (list, tuple)) else (raw,)
    return [com.query(item, interface) for item in items]


def coords(result):
    ok, x, y, z = result
    checked(ok and all(map(math.isfinite, (x, y, z))), "Координаты модели")
    return x, y, z


def seam_face(faces, p):
    # Longitudinal thickness face where the base profile starts.
    mid = (p.R(p.height/2) - p.radial_step()/2, 0., p.height/2)
    fixed = [f for f in faces if f.IsPlanar and f.GetDistanceToPoint(*mid) < .001]
    checked(len(fixed) == 1, "Неподвижная грань на продольной кромке")
    return fixed[0]


def edges(com, face):
    return [com.query(e, "IEdge") for e in face.LimitingEdges]


def cut_sketch(com, part, lip, transition, p, curve_builder=None):
    """Map the polar cut to the actual sketch axes, independent of edge order."""
    q = com.query
    arcs = sorted((edge for edge in edges(com, lip) if edge.IsArc),
                  key=lambda e: e.MathCurve.Radius)
    checked(len(arcs) == 2, "Дуги развёрнутой площадки")
    small, large = arcs
    sketch = q(part, "IModelContainer").Sketchs.Add()
    sketch.Plane = lip
    sketch.Name = "Линия подрезки нахлёста"
    checked(sketch.Update(), "Плоскость выреза")

    def project(point):
        ok, x, y = sketch.GetPointProjectionToXY(*point)
        checked(ok, "Проекция на эскиз выреза")
        return complex(x, y)

    center = project(coords(small.MathCurve.GetCentre()))
    radius = small.MathCurve.Radius
    ends = [coords(large.GetPoint(v)) for v in (True, False)]
    ends.sort(key=lambda pt: transition.GetDistanceToPoint(*pt))
    checked(transition.GetDistanceToPoint(*ends[0]) < .001, "Начало нахлёста")
    start, end = (project(pt)-center for pt in ends)
    axis = start/abs(start)
    mirror = (end/start).imag < 0

    def local(pt):
        return center + axis * (pt.conjugate() if mirror else pt)

    def array(values):
        return com.client.VARIANT(com.pc.VT_ARRAY | com.pc.VT_R8, values)

    curves = list((curve_builder or flat_lap_curves)(p, radius))
    raw = sketch.BeginEdit()
    try:
        view = q(raw, "IKompasDocument2D").ViewsAndLayersManager.Views.ActiveView
        geo = q(view, "IDrawingContainer")
        for points, weights in curves:
            poles = [local(pt) for pt in points]
            xy = [v for pt in poles for v in (pt.real, pt.imag)]
            order = len(poles)  # API7 takes order, i.e. polynomial degree + 1.
            spline = geo.Nurbses.Add()
            checked(spline.SetNurbsParams(array(xy), array(weights),
                                          array([0.]*order + [1.]*order), order, False),
                    "Параметры кривой выреза")
            spline.Style = 1
            checked(spline.Update(), "Кривая выреза")
        # Close the contour beyond the free edge and both rims.
        outer, inner = curves[-1][0][-1], curves[0][0][0]
        # Leave the outer rim along a tangent, then stay outside the
        # free radial edge. The final chord lies inside the small rim.
        angle = abs(math.atan2((end/axis).imag, (end/axis).real))
        extra = min(.03, angle/2)
        far = angle + extra
        tangent = abs(outer)*math.tan(far-math.atan2(outer.imag, outer.real))
        border = [outer, outer*(1+1j*tangent/abs(outer)),
                  abs(inner)*complex(math.cos(far), math.sin(far)), inner]
        for a, b in zip(border, border[1:]):
            line = geo.LineSegments.Add()
            u, v = local(a), local(b)
            line.X1, line.Y1, line.X2, line.Y2 = u.real, u.imag, v.real, v.imag
            line.Style = 1
            checked(line.Update(), "Замыкание контура выреза")
    finally:
        checked(sketch.EndEdit(), "Завершение эскиза выреза")
    return sketch


def trim_lap(com, part, sm, container, p, curve_builder=None):
    """Apply real Unbend, Sheet Metal Cut and Rebend features."""
    root = com.query(part, "IFeature7")

    def faces():
        return model_objects(com, root, 6, "IFace")

    def bend(kind, side, label):
        checked(len(side) == 4, "Выбор четырёх сгибов")
        op = container.SheetMetalBendedStraightens.Add(kind)
        op.FixedFace = seam_face(faces(), p)
        op.BendObjects = com.client.VARIANT(com.pc.VT_ARRAY | com.pc.VT_DISPATCH, side)
        checked(op.Update() and op.Valid and root.Valid, label)

    cones = [face for face in faces() if face.IsCone]
    # The outer normals of the four cones have positive Z.
    bend(536, [f for f in cones if coords(f.GetNormal(.5, .5))[2] > 0], "Разогнуть")

    def sheet_side(sign):
        def aligned(face):
            x, _, z = coords(face.GetNormal(.5, .5))
            return sign * (x+p.k*z)/p.s > .999999
        side = [f for f in faces() if f.IsPlanar and aligned(f)]
        checked(len(side) == 4, "Плоские грани обечайки")
        return side

    # Walk the chain of adjacent faces from the main wall to the lip.
    remaining = sheet_side(-1)
    transition = max(remaining, key=lambda f: f.GetArea(0))
    remaining.remove(transition)
    while remaining:
        adjacent = [f for f in remaining if transition.IsConnectedWith(f)]
        checked(len(adjacent) == 1, "Соседняя грань перехода")
        lip = adjacent[0]
        remaining.remove(lip)
        if remaining:
            transition = lip
    sketch = cut_sketch(com, part, lip, transition, p, curve_builder)
    cut = container.SheetMetalCuts.Add()
    cut.Name = f"Нахлёст {p.lap:g} мм"
    cut.Sketch, cut.CutType, cut.Body, cut.Cut = sketch, 0, sm, True
    checked(cut.Update() and cut.Valid and root.Valid, "Вырез в листовом теле по толщине")
    bend(537, sheet_side(1), "Согнуть")
    validate_box(com.bounds(part), p)


def seam_points(curve, height):
    """v24 sometimes returns a trimmed circular end rim as a non-arc spline."""
    a, b = curve.ParamMin, curve.ParamMax
    points = [coords(curve.GetPoint(a + (b-a)*i/200)) for i in range(201)]
    if any(all(abs(z-end) < 1e-6 for _, _, z in points) for end in (0., height)):
        return []
    return points


def check_seam(com, faces, p=DEFAULT):
    """Measure the trimmed contact boundary in the folded B-rep."""
    cones = sorted((face for face in faces if face.IsCone), key=lambda f: f.GetArea(0))
    checked(len(cones) == 8, "Конические поверхности после подрезки")
    wall = cones[-1]
    z = p.height/2
    r = p.R(z)
    angle = p.lap/(2*r)
    lip = min(cones[:-1], key=lambda f: f.GetDistanceToPoint(r*math.cos(angle), r*math.sin(angle), z))
    spans = []
    widths = []
    radial_errors = []
    for edge in edges(com, lip):
        if edge.IsArc or edge.IsStraight:
            continue
        points = seam_points(edge.MathCurve, p.height)
        if not points:
            continue
        heights = []
        for x, y, z in points:
            heights.append(z)
            widths.append(p.R(z)*math.atan2(y, x))
            radial_errors.append(abs(math.hypot(x, y) - p.R(z)))
        spans.append((min(heights), max(heights)))
    at = 0.
    for lo, hi in sorted(spans):
        checked(abs(lo-at) < .001, "Непрерывность подрезанной кромки")
        at = hi
    checked(widths and abs(at-p.height) < .001, "Длина шва по высоте")
    if max(abs(v-p.lap) for v in widths) > .001 or max(radial_errors) > .001:
        raise RuntimeError(f"Нахлёст вне допуска. Ширина {min(widths):.6f}…{max(widths):.6f} мм, "
                           f"отклонение по радиусу {max(radial_errors):.6f} мм.")
    errors = []
    for i in range(41):
        z = p.height*i/40
        r = p.R(z)
        for fraction in (.01, .5, .99):
            angle = fraction*p.lap/r
            pt = (r*math.cos(angle), r*math.sin(angle), z)
            errors.extend(f.GetDistanceToPoint(*pt) for f in (wall, lip))
    checked(all(0 <= err <= .001 for err in errors), "Контакт поверхностей шва")
    print(f"По кромке {min(widths):.6f}…{max(widths):.6f} мм. "
          f"Контакт в 41 сечении, отклонение до {max(errors):.6f} мм.")


def check_lap(faces, clearance, p):
    # Check the two distinct conical faces against the same angular stations.
    cones = [face for face in faces if face.IsCone]
    checked(len(cones) == 8, "Ожидались четыре пары конических граней")
    errors = []
    for z in (1., p.height/4, p.height/2, 3*p.height/4, p.height-1):
        for fraction in (.1, .5, .9):
            angle = math.radians(p.lead_degrees * fraction)
            def distance(face, offset):
                r = p.R(z) + offset * p.s
                return face.GetDistanceToPoint(r*math.cos(angle), r*math.sin(angle), z)
            wall = min(cones, key=lambda face: distance(face, 0))
            lip = min((face for face in cones if face is not wall),
                      key=lambda face: distance(face, clearance))
            errors.extend((distance(wall, 0), distance(lip, clearance)))
    if any(not 0 <= e <= .001 for e in errors):
        raise RuntimeError(f"Отклонение поверхностей нахлёста до {max(errors):.6f} мм.")
    print(f"Нахлёст проверен в 15 точках. Макс. отклонение {max(errors):.6f} мм.")


def check_flat(com, feat, strips, p):
    faces = model_objects(com, feat, 6, "IFace")
    vertices = model_objects(com, feat, 8, "IVertex")
    base = max(faces, key=lambda face: face.GetArea(0))
    normal = coords(base.GetNormal(.5, .5))

    def project(point):
        return sum(x*y for x, y in zip(normal, point))

    levels = [project(coords(v.GetPoint())) for v in vertices if v.IsTopologyVertex]
    checked(levels, "Вершины листа")
    lo, hi = min(levels), max(levels)
    if abs(hi-lo-p.thickness) > .001 or any(min(h-lo, hi-h) > .001 for h in levels):
        raise RuntimeError(f"Развёртка не плоская. Толщина по вершинам {hi-lo:.6f} мм.")
    # The narrow end faces around the cut perimeter may remain curved.
    sides = [0, 0]
    for face in faces:
        if face.IsPlanar and abs(project(coords(face.GetNormal(.5, .5)))) > .999999:
            h = project(coords(face.GetPoint(.5, .5)))
            if abs(h-lo) < .001:
                sides[0] += 1
            elif abs(h-hi) < .001:
                sides[1] += 1
    checked(sides == [strips, strips], f"Развёрнуты не все участки листа {sides}")
    print(f"Развёртка проверена. По {strips} плоских участков с каждой стороны, толщина {hi-lo:.3f} мм.")


def unfold(com, part, sm, container, strips, clearance, p, repeat=False, leave_flat=False, trimmed=False):
    feat = check_bodies(com, sm)
    faces = model_objects(com, feat, 6, "IFace")
    if trimmed:
        check_seam(com, faces, p)
    elif clearance is not None:
        check_lap(faces, clearance, p)
    params = container.SheetMetalBendUnfoldParameters
    params.FixedFaces = seam_face(faces, p)
    checked(params.FixedFaces is not None and params.UpdateParam() and params.IsCreated,
            "Параметры развёртки")
    root = com.query(part, "IFeature7")
    for cycle in range(2 if repeat else 1):
        keep = False
        try:
            params.Unfold = True
            checked(params.Unfold and root.Valid, "Штатное разгибание")
            check_flat(com, check_bodies(com, sm), strips, p)
            keep = leave_flat and (not repeat or cycle == 1)
        finally:
            if not keep:
                params.Unfold = False
                checked(not params.Unfold and root.Valid, "Возврат в согнутое состояние")
                check_bodies(com, sm)
                validate_box(com.bounds(part), p)


def build(app, com, lower, upper, name, sketches_only=False, check_unfold=False,
          leave_flat=False, save=None, p=DEFAULT, *, curve_builder=None, native_flat=True):
    q = com.query
    document = app.Documents.Add(4, True)
    doc = q(document, "IKompasDocument3D")
    part = q(doc.TopPart, "IPart7")
    xy = (getattr(part, "GetDefaultObject", None) or part.DefaultObject)(1)
    checked(xy, "Плоскость XOY")
    geo = q(part, "IModelContainer")
    a = sketch_profile(com, geo, xy, lower, "Профиль низа")
    if upper is not None:
        plobj = q(part, "IAuxiliaryGeomContainer").Planes3D.Add(14)
        plane = q(plobj, "IPlane3DByOffset")
        plane.BasePlane, plane.Direction, plane.Offset = xy, True, p.height
        pm = q(plobj, "IModelObject")
        pm.Name = f"Плоскость верха +{p.height:g} мм"
        checked(pm.Update(), "Смещённая плоскость")
        b = sketch_profile(com, geo, pm, upper, "Профиль верха")
    if sketches_only:
        document.DocumentFrames.Item(0).ZoomPrevNextOrAll(2)
        return None

    container = q(part, "ISheetMetalContainer")
    shells = (container.SheetMetalRuledShells if upper is None
              else container.SheetMetalLinearRuledShells)
    sm = q(shells.Add(), "ISheetMetalBody")
    shell = q(sm, "ISheetMetalRuledShell")
    mod = q(sm, "IModelObject")
    mod.Name = "Конус с нахлёстом" if name in ("contact", "angular") else f"Конус с зазором ({name})"
    sm.Sketch = a
    sm.OperationResult = 1
    sm.Thickness, sm.ThicknessDirection = p.thickness, True
    sm.UnfoldType, sm.BendCoefficient = 0, 0.50
    shell.RuledBorder = 1
    shell.UseSegmentation = False
    if upper is None:
        sm.SetDepth(True, p.height)
        shell.SetDraftValue(True, math.degrees(math.atan(p.k)))
        shell.SetDraftOutward(True, True)
        shell.KeepRadius = False
        clearance = 0. if name in ("contact", "angular") else .2
    else:
        linear = q(sm, "ISheetMetalLinearRuledShell")
        linear.Sketch2 = b
        linear.AutoSegmentation = False
        clearance = None
    checked(mod.Update(), "Построение обечайки")
    box = validate_box(com.bounds(part), p)
    trimmed = name == "contact"
    if trimmed:
        check_bodies(com, sm)
        if curve_builder is None:
            trim_lap(com, part, sm, container, p)
        else:
            trim_lap(com, part, sm, container, p, curve_builder)
    if not native_flat:
        return box
    # After a cut, use the final body including the faces owned by the cut.
    unfold(com, part, part if trimmed else sm, container, len(lower), clearance, p,
           check_unfold, leave_flat, trimmed)
    com.fit(document, doc, leave_flat, p)
    if save:
        if save.exists():
            raise FileExistsError(save)
        document.SaveAs(str(save))
        checked(save.is_file() and save.stat().st_size > 0, "Сохранение детали")
    return box

class WindowsCom:
    def __init__(self):
        import pythoncom
        import win32com.client as client
        self.pc,self.client=pythoncom,client
        self.api=client.gencache.EnsureModule(API7_LIBID,0,1,0)
        checked(self.api,"Библиотека типов API7")

    def query(self,obj,name):
        checked(obj is not None, f"Получение {name}")
        cls=getattr(self.api,name)
        raw=getattr(obj,"_oleobj_",obj)
        return cls(raw.QueryInterface(cls.CLSID,self.pc.IID_IDispatch))

    def fit(self, document, doc, flat, p):
        view = self.query(doc, "IKompasDocument3D1").ViewProjectionManager
        if flat:
            # Face the plane tangent to the seam.
            a, b = 1/p.s, p.k/p.s
            axes = [0,1,0,0, -b,0,a,0, a,0,b,0]
            if getattr(p, "seam_angle", 0):
                angle = math.radians(p.seam_angle)
                c, s = math.cos(angle), math.sin(angle)
                for i in (0, 4, 8):
                    x, y = axes[i:i+2]
                    axes[i:i+2] = [x*c-y*s, x*s+y*c]
            if getattr(p, "inclination", None):
                for i in (0, 4, 8):
                    axes[i:i+3] = p.world(*axes[i:i+3])
        elif getattr(p, "inclination", None):
            tilt = math.sqrt(1-.35**2)
            axes = [1,0,0,0, 0,.35,tilt,0, 0,-tilt,.35,0]
        else:
            x = .57
            z = math.sqrt(1-x*x)
            axes = [-x,0,-z,0, 0,1,0,0, z,0,-x,0]
        matrix = self.client.VARIANT(self.pc.VT_ARRAY | self.pc.VT_R8, axes + [0,0,0,1])
        view.SetMatrix3D(matrix, view.Scale)
        doc.HideAllPlaces = True
        document.DocumentFrames.Item(0).ZoomPrevNextOrAll(2)

    def attach(self):
        try:
            obj=self.client.GetActiveObject("KOMPAS.Application.7")
        except self.pc.com_error:
            try:
                from win32com.client import dynamic
                legacy=self.client.GetActiveObject("KOMPAS.Application.5")
                obj=dynamic.Dispatch(legacy._oleobj_).ksGetApplication7()
            except (self.pc.com_error,AttributeError) as e:
                raise RuntimeError("Сначала откройте КОМПАС V24 в этой сессии Windows с теми же правами.") from e
        return self.query(obj,"IApplication")

    @staticmethod
    def normalize(vals):
        if len(vals)!=6 or not all(isinstance(v,Real) and math.isfinite(v) for v in vals):
            raise RuntimeError("API7 не вернул шесть координат габарита.")
        v=list(map(float,vals))
        return tuple(min(v[i],v[i+3]) for i in range(3))+tuple(max(v[i],v[i+3]) for i in range(3))

    def bounds(self,part):
        try:
            v=part.GetGabarit(False,False)
            if isinstance(v,(tuple,list)) and len(v)==7:
                if type(v[0]) is bool:
                    checked(v[0],"Габарит тел")
                    return self.normalize(v[1:])
                if type(v[-1]) is bool:
                    checked(v[-1],"Габарит тел")
                    return self.normalize(v[:-1])
        except (self.pc.com_error,TypeError):
            pass
        from win32com.client import dynamic
        refs = [self.client.VARIANT(self.pc.VT_BYREF|self.pc.VT_R8,0.0) for _ in range(6)]
        result=dynamic.Dispatch(part._oleobj_).GetGabarit(False,False,*refs)
        checked(result,"Габарит тел")
        return self.normalize([r.value for r in refs])

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("contact", "angular", "clearance", "endpoints"), default="contact")
    parser.add_argument("--dry-run", action="store_true", help="Расчёт без КОМПАС.")
    parser.add_argument("--sketches-only", action="store_true", help="Создать только эскизы.")
    parser.add_argument("--check-unfold", action="store_true", help="Повторить цикл развёртки.")
    parser.add_argument("--unfold", action="store_true", help="Оставить деталь развёрнутой.")
    parser.add_argument("--save", type=Path, help="Сохранить новую деталь .m3d без перезаписи.")
    parser.add_argument("--dimensions", nargs=5, metavar=("D", "d", "H", "t", "L"),
                        help="Диаметры, высота, толщина и нахлёст в мм.")
    parser.add_argument("--gui", action="store_true", help="Открыть окно ввода размеров.")
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    if args.sketches_only and (args.check_unfold or args.unfold or args.save):
        parser.error("--sketches-only несовместим с проверкой, развёрткой или сохранением тела")
    if args.save:
        args.save = args.save.resolve()
        if args.save.suffix.lower() != ".m3d" or args.save.exists() or not args.save.parent.is_dir():
            parser.error("Укажите новое имя .m3d в существующей папке.")
    if args.dimensions and args.mode != "contact":
        parser.error("--dimensions применяется к постоянному нахлёсту в режиме contact")
    from cone_dialog import parse_dimensions, show_dialog
    try:
        p = parse_dimensions(args.dimensions) if args.dimensions else DEFAULT
    except ValueError as error:
        parser.error(str(error))
    if args.gui or not argv:
        if args.mode != "contact" or args.sketches_only or args.save or args.dry_run:
            parser.error("Окно создаёт новую деталь в режиме contact без сохранения.")
        def create(params, flat):
            args.unfold = flat
            generate(args, params)
        show_dialog(create, p, args.unfold)
    else:
        generate(args, p)


def generate(args, p):
    from geometry import build_profiles, shell_profile
    from types import SimpleNamespace
    clearance = 0. if args.mode in ("contact", "angular") else .2
    print(f"Режим {args.mode}. Номинальный зазор по нормали {clearance:.2f} мм.")
    if args.mode == "endpoints":
        trial = build_profiles(mode="skew-trial", clearance=clearance, approximation="biarcs")
        profiles = [s["segments"] for s in trial["sections"]]
        print("Экспериментальная проекция 6 мм только на торцах. Зазор переменный.")
    else:
        profiles = [shell_profile(p, clearance)]
        if args.mode == "contact" and not args.sketches_only:
            print(f"Ширина нахлёста по дуге контакта {p.lap:.3f} мм после подрезки.")
        else:
            lead = math.radians(p.lead_degrees)
            print(f"Нахлёст по дуге Ø{p.bottom:g} и Ø{p.top:g} — {p.R(0)*lead:.3f} и {p.R(p.height)*lead:.3f} мм.")
    print("Дуги в эскизах:", *(len(s) for s in profiles))
    if args.dry_run:
        return

    def specs(segments):
        return [SimpleNamespace(cx=a["center"][0], cy=a["center"][1], radius=a["radius"],
                                a=math.radians(a["start_deg"]),
                                b=math.radians(a["start_deg"]+a["sweep_deg"]))
                for a in segments]

    import pythoncom
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        com = WindowsCom()
        upper = specs(profiles[1]) if len(profiles) == 2 else None
        box = build(com.attach(), com, specs(profiles[0]), upper, args.mode,
                    args.sketches_only, args.check_unfold, args.unfold, args.save, p)
        if box is None:
            print("Созданы только эскизы.")
        else:
            print("Одно листовое тело. Включена развёртка." if args.unfold
                  else "Одно листовое тело. Возврат к конусу проверен.")
        print(f"Сохранено в {args.save}" if args.save else "Новый документ не сохранён.")
    finally:
        pythoncom.CoUninitialize()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Остановлено: {exc}",file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)
