"""End planes and rims of ID 274, including the raised longitudinal seams."""
from dataclasses import dataclass,replace
import math

from geometry import shell_profile
from ruled_lap_v24 import coords,model_objects
from razvertka.composite.joints import TOL
from razvertka.composite.model import KitError
from ..cone_06.adapter import Cone6
from ..cylinder_02.adapter import ObliqueCylinder
from ..tee_03.model import Rim
from .adapter import Diffuser
from .geometry import solve


def _require(ok,message,role='root'):
    if not ok:
        raise KitError('UNVERIFIED_JOINT',message,role)


def _minus(a,b):
    return tuple(x-y for x,y in zip(a,b))


def check_positions(layout,actual):
    ref = solve(dict(layout.inputs))
    _require(len(ref.members)==len(layout.members) and layout.joints==ref.joints and
             set(actual)=={m.role for m in ref.members},'Проверьте состав и стыки отвода.')
    params = {}
    for m,target in zip(layout.members,ref.members):
        role = target.role
        _require((m.role,m.key,m.inputs)==(role,target.key,target.inputs),
                 'Другой тип или срез звена.',role)
        pose = target.pose
        data = dict(m.inputs)
        if m.key==Cone6.key:
            shift = math.sumprod(_minus(pose.origin,m.pose.origin),pose.z)
            pose = replace(pose,origin=pose.point((0.,0.,-shift)))
            params[role] = replace(Cone6().prepare(data).geometry,shift=shift)
        else:
            params[role] = ObliqueCylinder().prepare(data).geometry
        _require(not any(Diffuser.moved(p,pose,layout) for p in (m.pose,actual[role].pose)),
                 'Нарушено положение звена отвода.',role)
    return params


@dataclass(frozen=True)
class Ellipse:
    origin: tuple
    axis: tuple
    a: float
    b: float

    def point(self,t):
        x,y,z = self.origin
        dx,dy,_ = self.axis
        u = self.a*math.cos(t)
        return x+dx*u,y+dy*u,z+self.b*math.sin(t)

    def bound(self,other):
        # The two ellipses have the same axis directions. This bounds
        # the difference for all corresponding points, not just samples.
        return math.dist(self.origin,other.origin)+max(abs(self.a-other.a),abs(self.b-other.b))


def ellipse(pose,p,joint,layer=0):
    """Section of the main wall (-1 inner, 0 outer) or full raised lip (+1)."""
    nx,ny,_ = joint.normal
    tangent = (ny,-nx,0.)
    axis = (pose.z[1],-pose.z[0],0.)
    delta = _minus(joint.center,pose.origin)
    u,z = math.sumprod(delta,axis),math.sumprod(delta,pose.z)
    c,s = math.sumprod(tangent,axis),math.sumprod(tangent,pose.z)
    k = p.k
    r = p.diameter/2-k*z+layer*p.radial_step()
    # y² = (r - k*s*t)² - (u + c*t)². Complete the square in t.
    g = c*c-(k*s)**2
    _require(g>0 and r>0,'Не замкнуто сечение звена.')
    t = -(r*k*s+u*c)/g
    b2 = (r-u)*(r+u)+g*t*t
    _require(b2>0,'Проверьте радиус сечения.')
    center = tuple(x+t*d for x,d in zip(joint.center,tangent))
    return Ellipse(center,tangent,math.sqrt(b2/g),math.sqrt(b2))


def steps(layout,params=None):
    """Upper bounds on nominal inner steps and local deviations at raised seams."""
    members = {m.role:m for m in layout.members}
    if params is None:
        params = check_positions(layout,members)
    result = []
    for j in layout.joints:
        def pair(layer):
            return [ellipse(members[r].pose,params[r],j,layer) for r in (j.first,j.second)]
        a,b = pair(0)
        u,v = pair(-1)
        l,r = pair(1)
        _require(a.bound(b)<=TOL,'Наружные кромки срезов не совпадают.')
        # Each inside contour must lie strictly inside the opposite outside.
        for outer,inner in ((a,v),(b,u)):
            _require(min(outer.a-inner.a,outer.b-inner.b)>
                     math.dist(outer.origin,inner.origin)+TOL,'Нет общей полосы контакта.')
        result.append((u.bound(v),max(l.bound(b),r.bound(a),a.bound(v),b.bound(u))))
    return result


def profiles(p,upper):
    """Exact intersections of both skins on three arcs, then the lip contact."""
    dx,dy = p.direction
    slope = p.slopes[upper]
    z0 = p.plane_at(upper,0.)
    for arc,n in zip(shell_profile(p.shell)[:3],(32,6,6)):
        cx,cy = arc['center']
        for inner in (False,True):
            r = arc['radius']-p.step*inner
            for i in range(n+1):
                t = math.radians(arc['start_deg']+arc['sweep_deg']*i/n)
                co,si = math.cos(t),math.sin(t)
                q = dx*co+dy*si
                z = (z0+slope*(cx*dx+cy*dy+r*q))/(1+slope*p.k*q)
                yield cx+(r-p.k*z)*co,cy+(r-p.k*z)*si,z
    for i in range(41):
        yield p.boundary(upper,i/40)


def cone_caps(api,part,member,layout,pose,p):
    from razvertka.kompas_v24 import assembly

    role,q = member.role,api.query
    faces = model_objects(api,q(part,'IFeature7'),6,'IFace')
    _require(faces,'Нет граней конического сектора.',role)
    body = q(faces[0].Body,'IBody7')
    _require(body.IsSolid,'Нет твёрдого тела сектора.',role)
    caps,other,walls = {-1:[],1:[]},[],[]
    for f in faces:
        _require(q(f.Body,'IBody7').Reference==body.Reference,'Лишнее тело звена.',role)
        owner = q(q(f,'IModelObject').Owner,'IModelObject')
        if f.IsPlanar and owner.ModelObjectType==26:
            n = coords(f.GetNormal(.5,.5))
            try:
                upper = p.face_side(coords(f.GetPoint(.5,.5)),n)
            except ValueError:
                other.append(f)
                continue
            sign = 1 if upper else -1
            _require(n[2]*sign>0,'Неверная сторона среза.',role)
            caps[sign].append(f)
        elif f.IsCone and owner.ModelObjectType==545:
            walls.append(f)
        elif owner.ModelObjectType not in (545,78):
            other.append(f)
    _require(len(walls)==8 and all(len(v)==4 for v in caps.values()),
             'Не подтверждены стенки или срезы конического сектора.',role)
    _require(not any(f.IsConnectedWith(c) for group in caps.values() for c in group for f in other),
             'Сторонняя операция изменила торец сектора.',role)
    bounds,errors = {},{}
    for side,end in assembly._ends(layout,member,pose,p).items():
        i,center,normal,_ = end
        pole = pose.point((0.,0.,p.plane_at(side>0,0.)))
        limit = math.dist(pole,center)+p.extent/abs(math.sumprod(normal,pose.z))
        limits = [assembly._plane(f,pose,end,limit,role) for f in caps[side]]
        bounds[i] = min(x for x,y in limits),max(y for x,y in limits)
        rim = Rim(api,caps[side])
        errors[i] = max(rim.distance(pt) for pt in profiles(p,side>0))
        _require(errors[i]<=TOL,f'Стык {i+1}. Ошибка кромки сектора {errors[i]:.6g} мм.',role)
    return bounds,errors


def verify_assembly(api,parts,layout,actual):
    from razvertka.kompas_v24 import assembly

    params = check_positions(layout,actual)
    limits = {}
    for m in layout.members:
        r = m.role
        args = api,parts[r],m,layout,actual[r].pose
        if m.key==Cone6.key:
            limits[r],_ = cone_caps(*args,params[r])
        else:
            limits[r],_ = assembly._section(*args)
    warnings = []
    for i,(inner,lip) in enumerate(steps(layout,params)):
        j = layout.joints[i]
        assembly._separation(limits[j.first][i],limits[j.second][i])
        # Round the conservative limits upwards, including in the short UI text.
        inside = math.ceil(inner*1000)/1000
        raised = math.ceil(lip*1000)/1000
        warnings.append(f'Стык {i+1}. Расчётная граница уступа внутри {inside:.3f} мм, '
                        f'в зоне швов {raised:.3f} мм.')
    return tuple(warnings)
