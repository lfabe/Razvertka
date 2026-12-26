"""Native transition sheet. Reuse the developed cut of a single eccentric corner."""
from math import dist, sumprod

import ruled_lap_v24 as cad
from razvertka.kompas_v24.section import set_profile
from ..cone_05.model import build_with_lap
from ..section import TOL
from .guides import guide_points


def stations(layout):
    """The first 21 rulings survive the cut, as do the eight edges of the flats."""
    points = guide_points(layout)
    rulers = [dist(a,b) for a,b in zip(points[0:-2:2],points[1:-2:2])]
    flats = [seg.length() for w in layout.profiles for seg in w if not seg.arc]
    return rulers,flats


def check_development(layout,observed):
    remaining = sorted(observed)
    rulers,flats = stations(layout)
    for size in sorted(rulers+flats):
        for i,seen in enumerate(remaining):
            if abs(seen-size)<=TOL:
                remaining.pop(i)
                break
        else:
            raise ValueError(f'В развёртке не найдена образующая или кромка длиной {size:.4f} мм.')


def _reposition(loft,layout):
    # Each profile is continuous. API7's curve parameter advances by arc
    # angle for a circular edge and by one for an entire line.
    for i,wire in enumerate(layout.profiles):
        first = i==0
        z = layout.height*i
        t = 0.
        for j,piece in enumerate(wire,1):
            t += abs(piece.sweep) if piece.arc else 1.
            ok,x,y,h,v,_ = loft.GetEdgePointParam(j,first)
            cad.checked(ok,'Чтение образующей')
            if abs(v-t)>1.e-9 or dist((x,y,h),(*piece.end,z))>1.e-7:
                cad.checked(loft.SetEdgePointParam(j,first,*piece.end,z,t,None),'Перенос образующей')


class TransitionSurface:
    bends = 17
    strips = 21

    def __init__(self,layout):
        self.frame = layout
        self.cone = layout.cone
        self.origin = layout.contact(layout.height/2,0.)

    def shell(self,com,context,part,geo,container,roles):
        t = self.frame
        q = com.query
        if context.before:
            m = context.before.measurement
            plane = q(roles['upperPlane'],'IPlane3DByOffset')
            if abs(plane.Offset-t.height)>1.e-9:
                plane.Offset = t.height
                cad.checked(plane.Update(),'Высота верхнего профиля')
                context.mark()
            for i,role in enumerate(('profile','upperProfile')):
                context.session.assert_current()
                set_profile(com,roles[role],t.profiles[i],before=m.profiles[i],mark=context.mark)
            sm = q(roles['shell'],'ISheetMetalBody')
            _reposition(q(sm,'ISheetMetalLinearRuledShell'),t)
            sm.Thickness = t.inputs.s
            cad.checked(roles['shell'].Update() and roles['shell'].Valid,'Перестроение перехода')
            context.mark()
            return

        def sketch(plane,wire,name):
            sk = q(geo.Sketchs.Add(),'ISketch')
            sk.Name,sk.Plane = name,plane
            cad.checked(sk.Update(),name)
            set_profile(com,sk,wire)
            return sk

        xy = part.DefaultObject(1)
        base = sketch(xy,t.profiles[0],'Нижний профиль')
        plane = q(q(part,'IAuxiliaryGeomContainer').Planes3D.Add(14),'IPlane3DByOffset')
        plane.BasePlane,plane.Direction,plane.Offset = xy,True,t.height
        plane.Name = 'Плоскость верхнего торца'
        cad.checked(plane.Update() and plane.Valid,'Плоскость верхнего торца')
        top = sketch(plane,t.profiles[1],'Верхний профиль')
        sm = q(container.SheetMetalLinearRuledShells.Add(),'ISheetMetalBody')
        sm.Sketch,sm.OperationResult = base,1
        sm.Thickness,sm.ThicknessDirection = t.inputs.s,True
        sm.UnfoldType,sm.BendCoefficient = 0,.5
        ruled = q(sm,'ISheetMetalRuledShell')
        ruled.RuledBorder,ruled.UseSegmentation = 1,False
        loft = q(sm,'ISheetMetalLinearRuledShell')
        loft.Sketch2,loft.AutoSegmentation = top,False
        obj = q(sm,'IModelObject')
        obj.Name = 'Переходный патрубок с нахлёстом'
        cad.checked(obj.Update() and obj.Valid,'Обечайка перехода по двум сечениям')
        roles.update(profile=q(base,'IModelObject'),upperPlane=q(plane,'IModelObject'),
                     upperProfile=q(top,'IModelObject'),shell=obj)

    def fixed(self,faces):
        matches = [f for f in faces if f.IsPlanar and 0<=f.GetDistanceToPoint(*self.frame.anchor)<=TOL]
        cad.checked(len(matches)==1,'Неподвижная грань шва перехода')
        return matches[0]

    def outer(self,face):
        surface = face.MathSurface
        u = (surface.ParamUMax+surface.ParamUMin)/2
        v = (surface.ParamVMax+surface.ParamVMin)/2
        x,y,z = cad.coords(face.GetPoint(u,v))
        a,b,_ = cad.coords(face.GetNormal(u,v))
        p = self.frame.inputs
        return (x-p.X*z/p.H)*a+(y-p.Y*z/p.H)*b>0.

    def side(self,faces):
        normal = self.frame.normal
        result = [f for f in faces if f.IsPlanar and
                  sumprod(normal,cad.coords(f.GetNormal(.5,.5)))>.999999]
        cad.checked(len(result)==self.strips,'Наружные участки развёртки перехода')
        return result

    def check(self,context,com,body):
        faces = cad.model_objects(com,body,6,'IFace')
        unique = {edge.Reference:edge for face in self.side(faces)
                  for edge in cad.edges(com,face) if edge.IsStraight}
        check_development(self.frame,[edge.GetLength(1) for edge in unique.values()])


def build(context,layout,roles):
    return build_with_lap(context,TransitionSurface(layout),roles)
