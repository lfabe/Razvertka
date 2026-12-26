"""Cut, measure and unfold a rolled sheet at a transverse cylindrical surface."""
import math

from ruled_lap_v24 import check_bodies,check_flat,checked,coords,model_objects
from razvertka.kompas_v24.tree import _items
from razvertka.kompas_v24.profile import edit_sketch
from ..cylinder_01.reader import TOL
from ..cylinder_02.model import build_trimmed
from .geometry import Header


def stations(p,inner):
    """Corresponding points on the physical cut and both sides of the flat."""
    depth = p.thickness if inner else 0.
    x = p.diameter/2-depth
    if isinstance(p,Header):
        # The entire bore is in the large arc, beyond the lap transition.
        b = math.radians(p.seam_angle)
        for i in range(64):
            point = p.opening(math.tau*i/64,x)
            angle = (math.atan2(point[1],point[0])-b)%math.tau
            yield point,(x,(p.diameter-p.thickness)/2*angle,point[2])
        return
    station = 0.
    for n,arc in enumerate(p.profile()):
        cx,cy = arc['center']
        radius = arc['radius']-depth
        start = math.radians(arc['start_deg'])
        sweep = math.radians(arc['sweep_deg'])
        length = (arc['radius']-p.thickness/2)*sweep
        count = 48 if n==0 else 8
        for i in range(count+1):
            t = start+sweep*i/count
            u,v = cx+radius*math.cos(t),cy+radius*math.sin(t)
            z = p.height_at(u,v)
            yield (u,v,z),(x,station+length*i/count,z)
        station += length


def saddle_settings(p,direction):
    # v24 may join the two sides of the lap in the Boolean cut. Try the
    # opposite normal and a shorter tool which still covers the entire
    # projection of the stock, with 5 mm of clearance. Same cylinder.
    short = p.stock*p.b+(p.diameter/2+p.thickness)*p.a+5.
    for normal in (direction,not direction):
        yield normal,p.depth(True)
        yield normal,short


def update_tool(tool,feature,*,main):
    updated = tool.Update()
    error = feature.ObjectError
    if not main and error==34:
        return False
    checked(updated and tool.Valid and not error,f'Вырез по цилиндру, код {error}')
    return True


def _circle(com,sketch,p,creating):
    ok,u,v = sketch.GetPointProjectionToXY(*p.axis_point)
    checked(ok,'Проекция оси выреза')
    with edit_sketch(com,sketch) as (_,geo):
        circles = geo.Circles
        checked(circles.Count==int(not creating),'Состав эскиза врезки')
        circle = com.query(circles.Add() if creating else circles.Item(0),'ICircle')
        circle.Xc,circle.Yc,circle.Radius = u,v,p.cutter
        circle.Style = 1
        checked(circle.Update(),'Окружность врезки')


def trim(com,context,part,p,roles):
    q = com.query
    main = isinstance(p,Header)
    creating = context.before is None
    planes = q(part,'IAuxiliaryGeomContainer').Planes3D
    if creating:
        turn = q(planes.Add(15),'IPlane3DByAngle')
        turn.BasePlane,turn.BaseLine = part.DefaultObject(1),part.DefaultObject(72)
        turn.Name = 'Наклон врезки'
        roles['boreTilt'] = q(turn,'IModelObject')
    else:
        turn = q(roles['boreTilt'],'IPlane3DByAngle')
    initial = True if creating or main else turn.Direction
    turn.Direction,turn.Angle = initial,p.tool_angle if initial else p.angle
    checked(turn.Update() and turn.Valid,'Наклон врезки')
    plane = turn
    if main:
        if creating:
            plane = q(planes.Add(14),'IPlane3DByOffset')
            plane.BasePlane = turn
            plane.Name = 'Плоскость отверстия'
            roles['borePlane'] = q(plane,'IModelObject')
        else:
            plane = q(roles['borePlane'],'IPlane3DByOffset')
        plane.Direction,plane.Offset = True,p.station*p.b+2.
        checked(plane.Update() and plane.Valid,'Положение отверстия')

    context.session.assert_current()
    base = q(part,'IModelContainer')
    if creating:
        sketch = q(base.Sketchs.Add(),'ISketch')
        sketch.Plane = plane
        sketch.Name = 'Окружность врезки'
        checked(sketch.Update(),'Создание эскиза окружности')
        roles['boreSketch'] = q(sketch,'IModelObject')
    else:
        sketch = q(roles['boreSketch'],'ISketch')
    _circle(com,sketch,p,creating)
    context.session.assert_current()
    if creating:
        tool = q(base.Extrusions.Add(26),'ICutExtrusion')
        tool.Name = 'Отверстие трубы' if main else 'Седловина'
        tool.Sketch,tool.Cut,tool.Direction = sketch,True,2
        roles['boreCut'] = q(tool,'IModelObject')
    else:
        tool = q(roles['boreCut'],'ICutExtrusion')
    for side in (True,False):
        tool.SetExtrusionType(side,0)
    settings = [(True,None)] if main else saddle_settings(p,initial)
    for direction,depth in settings:
        context.session.assert_current()
        if direction!=turn.Direction:
            turn.Direction,turn.Angle = direction,p.tool_angle if direction else p.angle
            checked(turn.Update() and turn.Valid and sketch.Update(),'Разворот нормали седловины')
            _circle(com,sketch,p,False)
            context.session.assert_current()
        for side in (True,False):
            tool.SetDepth(side,p.depth(side) if main else depth)
        feature = q(tool,'IFeature7')
        if not update_tool(tool,feature,main=main):
            continue
        if main or len(model_objects(com,feature,6,'IFace'))==4:
            return
    raise RuntimeError('КОМПАС не построил четыре грани седловины. Измените угол шва B2.')


class Rim:
    """Use the actual edges. IFace projection can miss its own boundary in v24."""
    def __init__(self,com,faces):
        edges = {}
        for face in faces:
            for raw in _items(face.LimitingEdges):
                edge = com.query(raw,'IEdge')
                edges[edge.Reference] = edge.MathCurve
        self.curves = list(edges.values())

    def distance(self,point):
        # Consecutive samples usually lie on the same curve.
        best = math.inf
        for i,curve in enumerate(self.curves):
            error = curve.GetDistanceToPoint(*point)
            if 0<=error<best:
                best = error
                if best<1e-6:
                    if i:
                        self.curves[0],self.curves[i] = curve,self.curves[0]
                    break
        return best


def on_boundary(com,f,x,y,z):
    return (0<=f.GetDistanceToPoint(x,y,z)<=TOL or
            Rim(com,[f]).distance((x,y,z))<=TOL)


def check_seam(com,faces,p):
    r = p.diameter/2
    walls = [f for f in faces if f.IsCylinder and abs(f.Radius-r)<=TOL]
    pair = set(range(len(walls)))
    b = math.radians(p.seam_angle)
    for i in range(41):
        t = b+p.lap/r*i/40
        x,y = r*math.cos(t),r*math.sin(t)
        top = p.height if isinstance(p,Header) else p.height_at(x,y)
        for z in (0.,top/2,top):
            pair = {n for n in pair if on_boundary(com,walls[n],x,y,z)}
            checked(len(pair)>=2,'Потерян контакт шва у врезки')
    checked(len(pair)==2,'Неоднозначный нахлёст врезки')
    mid = r-p.thickness/2
    z = (p.height if isinstance(p,Header) else p.height_at(mid*math.cos(b),mid*math.sin(b)))/2
    point = (mid*math.cos(b),mid*math.sin(b),z)
    fixed = [f for f in faces if f.IsPlanar and 0<=f.GetDistanceToPoint(*point)<=TOL]
    checked(len(fixed)==1,'Продольная грань шва врезки')
    return fixed[0]


def check_folded(com,part,roles,p):
    check_bodies(com,roles['shell'])
    root = com.query(part,'IFeature7')
    faces = model_objects(com,root,6,'IFace')
    tool = com.query(roles['boreCut'],'IFeature7')
    cut = model_objects(com,tool,6,'IFace')
    verify_curve(com,p,cut)
    return check_seam(com,faces,p)


def verify_curve(com,p,cut):
    checked(cut and all(f.IsCylinder and abs(f.Radius-p.cutter)<=TOL for f in cut),
            'Радиус цилиндрического выреза')
    rim = Rim(com,cut)
    maximum = max(rim.distance(point) for inner in (False,True) for point,_ in stations(p,inner))
    checked(maximum<=TOL,f'Ошибка кромок врезки {maximum:.6g} мм')
    return maximum


def flat_distance(rim,walls,cut,point):
    # v24 can approximate an edge with a spline even where BOTH of
    # its bounded faces still meet at the analytical sheet boundary.
    delta = rim.distance(point)
    if delta>TOL:
        checked(all(any(0<=f.GetDistanceToPoint(*point)<=TOL for f in group)
                    for group in (walls,cut)), 'Сопряжение кромок в развёртке')
    checked(0<=delta<=.01,f'Отклонение ребра развёртки {delta:.6g} мм')
    return delta


def check_development(com,part,p):
    root = com.query(part,'IFeature7')
    check_flat(com,root,4,p)
    faces = model_objects(com,root,6,'IFace')
    b = math.radians(p.seam_angle)
    c,s = math.cos(b),math.sin(b)
    points = [coords(v.GetPoint()) for v in model_objects(com,root,8,'IVertex') if v.IsTopologyVertex]
    stations_y = [y*c-x*s for x,y,_ in points]
    checked(abs(min(stations_y))<=TOL and abs(max(stations_y)-p.blank_length)<=TOL,
            'Ширина развёртки врезки')
    cut = [f for f in faces if not f.IsPlanar]
    walls = [f for f in faces if f.IsPlanar and
             abs(math.sumprod(coords(f.GetNormal(.5,.5)),(c,s,0.)))>.999999]
    rim = Rim(com,cut)
    return max(flat_distance(rim,walls,cut,(x*c-y*s,x*s+y*c,z))
               for inner in (False,True) for _,(x,y,z) in stations(p,inner))


def build(context,p,roles):
    errors = []
    def check(com,part,params):
        errors.append(check_development(com,part,params))
    roles = build_trimmed(context,p,roles,trim,check_folded,check)
    value = f'{max(errors):.6f}'.replace('.',',')
    context.notice = f'Отклонение кромки развёртки в проверенных точках до {value} мм.'
    return roles
