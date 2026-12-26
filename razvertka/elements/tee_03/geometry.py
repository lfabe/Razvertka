"""A transverse cylindrical tool in the local coordinates of a rolled sheet."""
from dataclasses import dataclass
import math

from ..cylinder_01.reader import TOL
from ..cylinder_02.geometry import RotatedShell


@dataclass(frozen=True)
class CutShell(RotatedShell):
    seam_angle: float = 0.
    angle: float = 90.
    offset: float = 0.
    station: float = 200.
    cutter: float = 30.

    def __post_init__(self):
        super().__post_init__()
        if not 0<=self.seam_angle<360 or not 0<self.angle<=90:
            raise ValueError('Углы должны быть в пределах 0° < A ≤ 90° и 0° ≤ B < 360°.')
        if self.cutter<=TOL or self.station<=TOL or not all(map(math.isfinite,
                (self.offset,self.station,self.cutter,self.height/self.a))):
            raise ValueError('Проверьте положение и диаметр выреза.')

    @property
    def a(self):
        return math.sin(math.radians(self.angle))

    @property
    def b(self):
        return math.cos(math.radians(self.angle)) if self.angle!=90. else 0.

    @property
    def axis(self):
        return self.a,0.,self.sign*self.b

    @property
    def axis_point(self):
        return 0.,-self.sign*self.offset,self.station

    @property
    def tool_angle(self):
        return self.angle if self.sign==1 else 180.-self.angle

    def depth(self,forward):
        # With ICutExtrusion.Cut=True the direct side faces back into the pipe.
        if forward and self.sign==1:
            return 2.
        return (self.stock+self.diameter+2*self.cutter+100.)/self.a

    def tool_radius_at(self,x,y,z):
        return math.hypot(self.b*x-self.sign*self.a*(z-self.station),y+self.sign*self.offset)


def _arc(center,radius,start,sweep):
    """Monotone pieces between successive quadrant boundaries, in degrees."""
    stop = start+sweep
    while start<stop:
        end = min(stop,90.*(math.floor(start/90)+1))
        yield center,radius,radius,start,end
        start = end


def _box(piece):
    # Each piece is a quadrant-limited arc or a radial edge of the sheet.
    (u,v),r,s,a,b = piece
    a,b = math.radians(a),math.radians(b)
    x,y = u+r*math.cos(a),v+r*math.sin(a)
    z,w = u+s*math.cos(b),v+s*math.sin(b)
    return min(x,z),max(x,z),min(y,w),max(y,w)


def _fits(piece,offset,inside,level=0):
    """Subdivide only inconclusive intervals. Never approve from samples alone."""
    x0,x1,y0,y1 = _box(piece)
    near = max(0.,y0-offset,offset-y1)
    far = max(abs(y0-offset),abs(y1-offset))
    if inside(x0,x1,near,far):
        return True
    if level>=30 or max(x1-x0,y1-y0)<=1e-7:
        return False
    center,r,s,a,b = piece
    t,m = (r+s)/2,(a+b)/2
    return (_fits((center,r,t,a,m),offset,inside,level+1)
            and _fits((center,t,s,m,b),offset,inside,level+1))


def _bounds(pieces):
    boxes = [_box(piece) for piece in pieces]
    return tuple(f(values) for f,values in zip((min,max,min,max),zip(*boxes)))


class Header(CutShell):
    sign = 1

    def __post_init__(self):
        super().__post_init__()
        r = self.diameter/2
        edge = abs(self.offset)+self.cutter
        if edge>=r-self.thickness-TOL:
            raise ValueError('Отверстие выходит за внутренний радиус трубы. Уменьшите |C| или d.')
        self.clear_seam(tuple(_arc((0.,0.),self.cutter,0.,360.)))

    def clear_seam(self,pieces):
        r = self.diameter/2
        _,_,y0,y1 = _bounds(pieces)
        if max(abs(y0-self.offset),abs(y1-self.offset))>=r-self.thickness-TOL:
            raise ValueError('Ответвление с нахлёстом выходит за стенку трубы. Уменьшите |C| или d.')

        def between(x0,x1,near,far):
            z0 = math.sqrt((r-self.thickness)**2-far**2)
            z1 = math.sqrt(r*r-near**2)
            return (self.station+(self.b*z0+x0)/self.a>TOL
                    and self.station+(self.b*z1+x1)/self.a<self.height-TOL)

        if not all(_fits(p,self.offset,between) for p in pieces):
            raise ValueError('Недостаточно места до торца трубы. Измените L1, L2 или A.')
        phis = [math.asin((y-self.offset)/radius)
                for y in (y0,y1) for radius in (r-self.thickness,r+self.thickness)]
        start = math.radians(self.seam_angle)-2*math.atan(self.q)
        end = math.radians(self.seam_angle)+self.lap/r
        if any(start<=max(phis)+turn+TOL/r and end>=min(phis)+turn-TOL/r for turn in (0.,math.tau)):
            raise ValueError('Врезка задевает шов или переход трубы. Измените B1.')

    def opening(self,theta,radius):
        y = self.cutter*math.sin(theta)-self.offset
        x = math.sqrt(radius**2-y**2)
        return x,y,self.station+(self.cutter*math.cos(theta)+self.b*x)/self.a


class Saddle(CutShell):
    sign = -1

    def __post_init__(self):
        super().__post_init__()
        # The stock end must be entirely inside the cylinder. Otherwise
        # a second body could remain beyond the far intersection.
        def inside(x0,x1,near,far):
            z = (self.station-self.stock)*self.a
            return math.hypot(far,max(abs(z-self.b*x0),abs(z-self.b*x1)))<self.cutter-TOL

        if not all(_fits(p,self.offset,inside) for p in self.outline):
            raise ValueError('Слишком большой заход L5, смещение C или диаметр d.')
        if not self.clears(self.cutter,self.station*self.a):
            raise ValueError('Седловина достигает свободного торца. Увеличьте L3.')

    @property
    def outline(self):
        # In a section the extremal stations lie on the boundary: the
        # longitudinal term is linear in x and the other depends only on y.
        pieces = []
        arcs = self.profile()
        for arc in arcs:
            for depth in (0.,self.thickness):
                pieces.extend(_arc(arc['center'],arc['radius']-depth,arc['start_deg'],arc['sweep_deg']))
        for arc,key in ((arcs[0],'start_deg'),(arcs[-1],'end_deg')):
            pieces.append((arc['center'],arc['radius']-self.thickness,arc['radius'],arc[key],arc[key]))
        return pieces

    @property
    def bounds(self):
        return _bounds(self.outline)

    def clears(self,radius,height):
        def outside(x0,x1,near,far):
            return height-self.b*x1>math.sqrt(radius**2-near**2)+TOL
        return all(_fits(p,self.offset,outside) for p in self.outline)

    def height_at(self,x,y):
        return self.station-(math.sqrt(self.cutter**2-(self.offset-y)**2)+x*self.b)/self.a
