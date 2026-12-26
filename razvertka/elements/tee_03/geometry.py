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


class Header(CutShell):
    sign = 1

    def __post_init__(self):
        super().__post_init__()
        r = self.diameter/2
        edge = abs(self.offset)+self.cutter
        if edge>=r-self.thickness-TOL:
            raise ValueError('Отверстие выходит за внутренний радиус трубы. Уменьшите |C| или d.')
        self.clear_seam(self.cutter)

    def clear_seam(self,envelope):
        r = self.diameter/2
        edge = abs(self.offset)+envelope
        if edge>=r-self.thickness-TOL:
            raise ValueError('Ответвление с нахлёстом выходит за стенку трубы. Уменьшите |C| или d.')
        z = math.sqrt((r-self.thickness)**2-edge**2)
        lo = self.station+(self.b*z-envelope)/self.a
        hi = self.station+(self.b*r+envelope)/self.a
        if lo<=TOL or hi>=self.height-TOL:
            raise ValueError('Врезка достигает торца трубы. Измените L1, L2 или A.')
        # All radii of the upper wall, including the transition into the lap.
        # A rectangular bound in the transverse coordinate also covers the
        # higher lip, whose end is beyond the first full turn.
        phis = [math.asin((-self.offset+sign*envelope)/radius)
                for sign in (-1,1) for radius in (r-self.thickness,r+self.thickness)]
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
        if self.low<=TOL:
            raise ValueError('Седловина достигает свободного торца. Увеличьте L3.')
        # All points of the stock end must be inside the tool. Otherwise
        # material would remain as a second body beyond the far intersection.
        if math.hypot(self.offset,(self.station-self.stock)*self.a)+self.diameter/2+self.thickness>=self.cutter-TOL:
            raise ValueError('Слишком большой заход L5, смещение C или диаметр d.')

    @property
    def low(self):
        return self.station-(self.cutter+self.b*(self.diameter/2+self.thickness))/self.a

    def height_at(self,x,y):
        return self.station-(math.sqrt(self.cutter**2-(self.offset-y)**2)+x*self.b)/self.a
