"""Matched developable guides. X, Y always locate the upper centre from the lower one."""
from dataclasses import dataclass
from math import atan2, cos, degrees, dist, hypot, isfinite, pi, radians, sin, tau, tan

from ..cone_05.geometry import EccentricCone
from ..cone_05.trim import cut_path, native_profiles
from ..section import Piece


# v24 needs a distinct straight edge opposite each flat of the rectangular end.
HALF_FLAT = .055
QUADRANT = pi/2.
CORNERS = ((1,1),(-1,1),(-1,-1),(1,-1))


@dataclass(frozen=True)
class Transition:
    A: float = 300.
    B: float = 240.
    D: float = 200.
    H: float = 400.
    X: float = 0.
    Y: float = 0.
    R: float = 46.
    F: float = 48.
    s: float = 2.
    L: float = 6.


def _arc(center,radius,start,end):
    def point(t):
        return center[0]+radius*cos(t),center[1]+radius*sin(t)
    return Piece(point(start),point(end),center,end-start)


def _turn(center,theta):
    x,y = center
    return x*cos(theta)-y*sin(theta), x*sin(theta)+y*cos(theta)


def _guide(centers,radius,azimuth,extra,jog,relief,angle):
    """Four sides and quarters, split at the two sides of the seam.

    The little tangent arcs on a circular end meet the true circle exactly
    at ±angle. Their centres lie HALF_FLAT / sin(angle) from its centre.
    The straight segment is recessed by HALF_FLAT * tan(angle / 2).
    The other end uses concentric subdivisions with identical tangent angles.
    """
    sectors = []
    k = HALF_FLAT/sin(angle) if relief else 0.
    begin = int(azimuth//QUADRANT)
    theta = begin*QUADRANT
    for i in range(5):
        center = centers[(begin+i)%4]
        start = theta+i*QUADRANT
        end = start+QUADRANT
        def blend(direction,a,b):
            shifted = (center[0]+k*cos(direction),center[1]+k*sin(direction))
            return _arc(shifted,radius-k,a,b)
        if i:
            first = blend(start+angle,start,start+angle)
            sectors.extend((Piece(sectors[-1].end,first.start),first))
        if i==4:
            sectors.append(_arc(center,radius,start+angle,tau+jog))
        else:
            sectors.append(_arc(center,radius,start+angle if i else azimuth,end-angle))
            sectors.append(blend(end-angle,end-angle,end))
    return tuple(sectors+extra)


class Layout:
    """The seam sits on one corner cone. Its local z starts at the circle."""

    round_index = 1
    blend_angle = .012

    @classmethod
    def diameter_loss(cls):
        return 2*HALF_FLAT*tan(cls.blend_angle/2.)

    def __init__(self,p):
        self.inputs = p
        if any(type(x) not in (float,int) or not isfinite(x) for x in vars(p).values()):
            raise ValueError('Все размеры должны быть конечными числами.')
        if not 0 < 2*p.R < min(p.A-.1,p.B-.1,p.D):
            raise ValueError('Укажите наружный R меньше половины D, A и B. Оставьте по 0,1 мм для стенок.')
        if min(p.H,p.s,p.L) <= 0.:
            raise ValueError('Задайте положительные H, s и L.')
        if not 0. <= p.F < 360.:
            raise ValueError('Угол F должен быть от 0° до 360° без правой границы.')
        self.height = p.H
        origins = ((0.,0.),(p.X,p.Y))
        self.circle = origins[self.round_index]
        self.rect = origins[1-self.round_index]
        centers = tuple((self.rect[0]+i*(p.A/2-p.R),self.rect[1]+j*(p.B/2-p.R))
                        for i,j in CORNERS)
        quadrant = int(p.F//90)
        self.corner = centers[quadrant]
        dx,dy = (a-b for a,b in zip(self.corner,self.circle))
        self.rotation = atan2(dy,dx)
        seam = (p.F-degrees(self.rotation))%360.
        self.cone = EccentricCone(p.D,2*p.R,p.H,hypot(dx,dy),seam%360.,p.s,p.L)
        # Bound the loss of curvature radius on the offset side of every cone.
        k = HALF_FLAT/sin(self.blend_angle)
        span = (max(dist(c,self.circle) for c in centers)+p.D/2-p.R)/p.H
        if min(p.R,p.D/2-k) <= p.s*(1.+span**2):
            raise ValueError('Толщина велика для наклона стенок. Увеличьте H или R.')
        self.profiles = self._profiles(centers,quadrant)
        self.cut = cut_path(self.cone)

    def _profiles(self,centers,quadrant):
        p = self.inputs
        wires = native_profiles(self.cone)
        f = radians(p.F)
        # Unwrap angles across zero before comparing to the current quadrant.
        correction = f-self.cone.b
        jog = f-((self.cone.b-radians(wires[0][1]['start_deg']))%tau)
        last = f+(radians(wires[0][-1]['start_deg']+wires[0][-1]['sweep_deg'])-self.cone.b)%tau
        if not quadrant*QUADRANT+self.blend_angle < jog < f < last < (quadrant+1)*QUADRANT-self.blend_angle:
            raise ValueError('Шов должен поместиться на одном скруглении. Измените F, R или L.')

        def section(w,centers,radius,circular):
            extra = []
            for a in w[1:]:
                x,y = _turn(a['center'],self.rotation)
                start = radians(a['start_deg'])+correction
                extra.append(_arc((x+self.circle[0],y+self.circle[1]),a['radius'],
                                  start,start+radians(a['sweep_deg'])))
            pieces = _guide(centers,radius,f,extra,jog,circular,self.blend_angle)
            if any(seg.length() < .1-1.e-8 for seg in pieces):
                raise ValueError('Слишком короткая кромка. Измените F, R или длину нахлёста.')
            return pieces

        rectangle = section(wires[1],centers,p.R,False)
        circle = section(wires[0],(self.circle,)*4,p.D/2,True)
        return (rectangle,circle) if self.round_index else (circle,rectangle)

    def _axial(self,z):
        return self.height-z if self.round_index else z

    def contact(self,z,fraction):
        x,y,_ = self.cone.contact(z,fraction)
        u,v = _turn((x,y),self.rotation)
        return u+self.circle[0],v+self.circle[1],self._axial(z)

    def inverse(self,point):
        x,y,z = point
        a,b = _turn((x-self.circle[0],y-self.circle[1]),-self.rotation)
        return a,b,self._axial(z)

    @property
    def normal(self):
        p = self.cone
        x,y = cos(p.b),sin(p.b)
        a,b = _turn((x,y),self.rotation)
        c = (p.u*x-p.k) if self.round_index else (p.k-p.u*x)
        return tuple(v/hypot(1.,c) for v in (a,b,c))

    @property
    def anchor(self):
        start = self.contact(self.height/2,0.)
        return tuple(x-self.inputs.s*n/2 for x,n in zip(start,self.normal))
