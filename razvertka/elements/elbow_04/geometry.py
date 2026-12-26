"""ID 274. Cylindrical ends and tapered chords of one radial diffuser."""
from dataclasses import dataclass
from math import atan2,cos,degrees,dist,hypot,isfinite,pi,radians,sin,tan

from razvertka.composite.model import Joint,KitError,Layout,Member,Pose
from ..cone_06.adapter import Cone6
from ..cylinder_01.adapter import _number
from ..cylinder_02.adapter import ObliqueCylinder
from ..elbow_01.geometry import roles,seams,sector_count,titles,_radial,_tangent,_advance
from ..tee_04.adapter import placement


DIMENSIONS = ('D','d','s','L','R','C','l4','l1')


def _inputs(inputs):
    if type(inputs) is not dict or inputs.get('basis') not in ('outer','inner'):
        raise KitError('INVALID_INPUT','Укажите базу диаметров отвода.')
    try:
        m = sector_count(inputs.get('m'))
    except KitError as exc:
        raise KitError('INVALID_INPUT','Число конических секторов m должно быть целым от 1 до 99.') from exc
    fields = (*DIMENSIONS,*seams(m).values())
    if set(inputs)!={'basis','m',*fields}:
        raise KitError('INVALID_INPUT','Укажите размеры и положение шва каждого звена отвода.')
    v = {k:_number(inputs[k],k) for k in fields}
    if not v['D']>v['d']>0 or min(v['s'],v['L'],v['l4'],v['l1'])<=0:
        raise ValueError('Нужны D > d > 0 и положительные s, L, l4, l1.')
    if not 0<v['C']<=180:
        raise ValueError('Задайте поворот 0° < C ≤ 180°.')
    return dict(v,m=m,basis=inputs['basis'])


def extensions(r,q,h,beta):
    """Signed continuations of the first and last chords to the cylinder axes."""
    denom = cos(beta)+cos(h)
    return r*sin(h+beta)/denom,q*sin(h-beta)/denom


def half_angle(r,q,h,length):
    """Along each right cone the common tangent sphere shrinks by l sin(beta)."""
    lo,hi = 0.,pi/2
    for _ in range(60):
        beta = (lo+hi)/2
        a,b = extensions(r,q,h,beta)
        if (length+a+b)*sin(beta)<r-q:
            lo = beta
        else:
            hi = beta
    return (lo+hi)/2


@dataclass(frozen=True)
class Bend:
    r: float
    q: float
    h: float
    beta: float
    psi: float
    chord: float
    start: float
    finish: float

    @classmethod
    def from_inputs(cls,v):
        extra = v['s'] if v['basis']=='inner' else 0.
        r,q = v['D']/2+extra,v['d']/2+extra
        h = radians(v['C'])/(2*v['m'])
        if not v['R']>r:
            raise ValueError('Увеличьте R. Требуется больше наружного радиуса входа.')
        length = 2*v['R']*sin(h)
        beta = half_angle(r,q,h,length*v['m'])
        psi = atan2(sin(h),cos(beta)+cos(h))
        a,b = extensions(r,q,h,beta)
        if not 0<beta<pi/2 or not 0<psi<h or not length+b>.001:
            raise ValueError('Недостаточная длина конического сектора. Проверьте R, C и m.')
        return cls(r,q,h,beta,psi,length,a,b)

    def junctions(self,v):
        """Axis intersections, tangent radii and distances to the two cut axes."""
        n = v['m']
        c,s = cos(self.h),sin(self.beta)
        for i in range(n+1):
            t = 2*i*self.h
            pos = tuple(v['R']*u for u in _radial(t))
            if i==0:
                pos = _advance(pos,_tangent(self.h),-self.start)
            if i==n:
                pos = _advance(pos,_tangent(t-self.h),self.finish)
            radius = (self.r if not i else self.q if i==n else
                      self.r-s*(i*self.chord+self.start))
            if i in (0,n):
                # Ellipse centre lies on the cylindrical axis.
                cone = radius*s/(1+cos(self.beta)*c)
                cylinder = radius*s/(cos(self.beta)+c)
                center = _advance(pos,_tangent(t),cylinder)
                normal = _tangent(t+(self.psi if not i else -self.psi))
            else:
                cone = radius*s/(c*c)
                normal = _tangent(t)
                center = _advance(pos,normal,cone*c)
            yield Cut(pos,radius,cone,center,normal)


@dataclass(frozen=True)
class Cut:
    crossing: tuple
    radius: float
    shift: float
    center: tuple
    normal: tuple


@dataclass(frozen=True)
class Sector(Member):
    """Upper stock allowance measured for this rebuild, outside the saved dimensions."""
    extra: float = 0.


def _end(v,bend,cut,first,common):
    role = 'inlet' if first else 'outlet'
    t = 0. if first else radians(v['C'])
    radius = bend.r if first else bend.q
    short = v['l4'] if first else v['l1']
    data = dict(common,D=v['D'] if first else v['d'],H=short+2*radius*tan(bend.psi),
                A=degrees(bend.psi))
    p = ObliqueCylinder().prepare(data).geometry
    sign = -1. if first else 1.
    w = tuple(x*sign for x in _tangent(t))
    origin = _advance(cut.center,w,p.height_at(0.)-p.stock)
    pose = Pose(origin,_radial(t),(0.,0.,-sign),w)
    return Member(role,ObliqueCylinder.key,data,pose)


def _cone(v,bend,i,role,lower,upper,common):
    t = (2*i-1)*bend.h
    first = bend.h-(bend.psi if i==1 else 0.)
    last = bend.h-(bend.psi if i==v['m'] else 0.)
    slope = tan(bend.beta)
    width = v['s'] if v['basis']=='inner' else 0.
    def diameter(cut):
        return 2*((cut.radius-width)/cos(bend.beta)-cut.shift*slope)
    length = dist(upper.crossing,lower.crossing)-lower.shift+upper.shift
    data = dict(common,D=diameter(lower),d=diameter(upper),H=length*cos(first),
                E=degrees(first),F=degrees(first+last))
    p = Cone6().prepare(data).geometry
    w = _tangent(t)
    origin = _advance(lower.crossing,w,lower.shift)
    pose = placement(p,_radial(t),(0.,0.,-1.),w,origin)
    return Sector(role,Cone6.key,data,pose)


def solve(inputs):
    try:
        v = _inputs(inputs)
        bend = Bend.from_inputs(v)
        cuts = tuple(bend.junctions(v))
    except (ValueError,ArithmeticError) as exc:
        raise KitError('INVALID_INPUT',str(exc)) from exc
    order = roles(v['m'])
    labels = titles(v['m'])
    members = []
    for i,role in enumerate(order):
        common = dict(basis=v['basis'],s=v['s'],L=v['L'],B=v[f'B{i+1}'])
        try:
            if i==0 or i==len(order)-1:
                member = _end(v,bend,cuts[0 if i==0 else -1],not i,common)
            else:
                member = _cone(v,bend,i,role,cuts[i-1],cuts[i],common)
            if not all(map(isfinite,member.pose.origin)):
                raise ValueError('Проверьте размеры отвода.')
        except (ValueError,ArithmeticError) as exc:
            raise KitError('INVALID_INPUT',f'{labels[role].capitalize()}. {exc}',role) from exc
        members.append(member)
    joints = tuple(Joint(order[i],order[i+1],c.center,c.normal) for i,c in enumerate(cuts))
    layout = Layout('elbow.04',v,tuple(members),joints)
    check_clearance(layout)
    return layout

def outline(layout,index,*,allowance=False):
    """Convex projection bounds, optionally including a full lip on either side."""
    v = layout.inputs
    m = layout.members[index]
    pose = m.pose
    ux,uy,uz = pose.z
    if m.key==ObliqueCylinder.key:
        p = ObliqueCylinder().prepare(dict(m.inputs)).geometry
        width = p.diameter/2+(p.thickness if allowance else 0.)
        sign = -1. if not index else 1.
        radial = (sign*uy,-sign*ux,0.)
        def point(side,free):
            u = width*side
            z = p.stock-(0. if free else p.height_at(u))
            return _advance(pose.point((0.,0.,z)),radial,u)[:2]
    else:
        p = Cone6().prepare(dict(m.inputs)).geometry
        radial = (uy,-ux,0.)
        def point(side,upper):
            r = (p.top if upper else p.bottom)/2+(p.step if allowance else 0.)
            u = side*r/(1+side*p.k*p.slopes[upper])
            z = p.plane_at(upper,u)
            return _advance(pose.point((0.,0.,z)),radial,u)[:2]
    return tuple(point(s,end) for s,end in ((-1,False),(1,False),(1,True),(-1,True)))


def _separated(a,b):
    # Separating axes of the two projected four-sided envelopes.
    for poly in (a,b):
        for i,(x,y) in enumerate(poly):
            dx,dy = x-poly[i-1][0],y-poly[i-1][1]
            length = hypot(dx,dy)
            left = [u*dy-w*dx for u,w in a]
            right = [u*dy-w*dx for u,w in b]
            if max(min(left)-max(right),min(right)-max(left))>.001*length:
                return True
    return False


def check_clearance(layout):
    boxes = [outline(layout,i,allowance=True) for i in range(len(layout.members))]
    for i,first in enumerate(boxes):
        for other in boxes[i+2:]:
            if not _separated(first,other):
                raise KitError('INVALID_INPUT','Недостаточно места для звеньев с нахлёстом. '
                               'Увеличьте R или измените C и количество секторов.')
