"""Read and update mixed line/arc cross sections without replacing sketch items."""
import math

from razvertka.elements.cylinder_02.reader import check_depth
from razvertka.elements.section import Piece, TOL, match_profile
from ruled_lap_v24 import WindowsCom, checked, coords, model_objects
from .profile import edit_sketch


def _read_edge(edge):
    start,end = (coords(edge.GetPoint(side)) for side in (True,False))
    if not edge.IsSketchEdge or not all(abs(p[2]) <= TOL for p in (start, end)):
        raise ValueError('Профиль должен находиться в плоскости XY.')
    if edge.IsStraight:
        return Piece(start[:2],end[:2])
    if not edge.IsArc:
        raise ValueError('В профиле допустимы отрезки и дуги окружностей.')
    curve = edge.MathCurve
    center = coords(curve.GetCentre())
    if not (abs(center[2]) <= TOL and curve.Radius > TOL and
            all(abs(math.dist(point,center)-curve.Radius) <= TOL for point in (start,end))):
        raise ValueError('Проверьте окружности профиля.')
    return Piece(start[:2],end[:2],center[:2],edge.GetLength(1)/curve.Radius)


def read_model(snapshot, decode):
    com = WindowsCom()
    q = com.query
    roles = snapshot.roles
    body = q(roles['shell'],'ISheetMetalBody')
    shell = q(body,'ISheetMetalRuledShell')
    if (body.Direction!=0 or not body.ThicknessDirection or shell.UseSegmentation
            or not abs(shell.DraftValue(True)) <= 1.e-9 or body.UnfoldType!=0
            or not abs(body.BendCoefficient-.5) <= 1.e-9):
        raise ValueError('Проверьте направление толщины, нулевой уклон и коэффициент 0,50.')

    def edges(key):
        return model_objects(com,q(roles[key],'IFeature7'),7,'IEdge')

    def cut(prefix):
        data = edges(prefix+'Sketch')
        if not all(e.IsSketchEdge and e.IsStraight for e in data):
            raise ValueError('Нужны прямые отрезки срезов.')
        return [(coords(e.GetPoint(True)),coords(e.GetPoint(False))) for e in data]

    profile = [_read_edge(e) for e in edges('profile')]
    actual = decode(profile,body.Thickness,cut('base'),cut('top'),body.Depth(True))
    for role in ('baseCut','topCut'):
        check_depth(q(roles[role],'ICutExtrusion'),actual.cut_depth/2)
    return actual


def _items(com, geo):
    result = []
    for collection, interface in ((geo.LineSegments,'ILineSegment'),(geo.Arcs,'IArc')):
        for i in range(collection.Count):
            obj = com.query(collection.Item(i),interface)
            a,b = (obj.X1,obj.Y1),(obj.X2,obj.Y2)
            if interface=='IArc':
                angle = (obj.Angle1-obj.Angle2 if obj.Direction else obj.Angle2-obj.Angle1)%360
                piece = Piece(a,b,(obj.Xc,obj.Yc),math.radians(angle))
            else:
                piece = Piece(a,b)
            result.append((piece,obj))
    return result


def set_profile(com, sketch, profile, *, before=None, mark=None):
    with edit_sketch(com,sketch) as (_,geo):
        if before is not None:
            items = _items(com,geo)
            order = match_profile(before,[p for p,_ in items])
            if len(profile)!=len(order):
                raise ValueError('Невозможно изменить число участков существующего эскиза.')
        for i,seg in enumerate(profile):
            if before is None:
                item = geo.Arcs.Add() if seg.arc else geo.LineSegments.Add()
                obj = com.query(item,'IArc' if seg.arc else 'ILineSegment')
                reverse = False
            else:
                index,reverse = order[i]
                old,obj = items[index]
                if old.arc!=seg.arc:
                    raise ValueError('Изменился тип участка профиля.')
            if seg.arc:
                obj.Xc,obj.Yc = seg.center
                obj.Radius = seg.radius_at()
                a = math.degrees(seg.angle)%360
                b = math.degrees(seg.angle+seg.sweep)%360
                obj.Angle1,obj.Angle2 = (b,a) if reverse else (a,b)
                obj.Direction = (seg.sweep<0.) != reverse
            else:
                a,b = (seg.end,seg.start) if reverse else (seg.start,seg.end)
                obj.X1,obj.Y1,obj.X2,obj.Y2 = *a,*b
            obj.Style = 1
            checked(com.query(obj,'IDrawingObject').Update(),f'Эскиз патрубка, участок {i+1}')
            if mark is not None:
                mark()
