"""Even-sided polygon. Radii refer to the nominal outer polygon before rounding."""
from dataclasses import dataclass
import math

from ..section import Piece, TOL, lap_ledge
from ..straight_section import StraightSection


def count(value):
    if (type(value) not in (int, float) or not 4 <= value <= 64 or value % 2 != 0):
        raise ValueError('Число граней n должно быть чётным от 4 до 64.')
    return int(value)


def apothem(n, radius, basis):
    angle = math.pi/count(n)
    if basis == 'inscribed':
        return radius
    if basis == 'circumscribed':
        return radius*math.cos(angle)
    raise ValueError('Выберите вписанную или описанную окружность.')


@dataclass(frozen=True)
class Polygon(StraightSection):
    Rm: float
    n: int
    H: float
    Rv: float
    s: float
    L: float
    P: float
    C1: float
    C2: float
    shift: float = 0.

    def __post_init__(self):
        self.check_dimensions()
        object.__setattr__(self, 'n', count(self.n))
        if self.Rm-self.Rv-self.s <= TOL:
            raise ValueError('Между скруглениями не осталось прямых граней. Увеличьте радиус сечения.')
        if 2*(self.Rv+self.s)*math.sin(math.pi/self.n) <= TOL:
            raise ValueError('Слишком короткая хорда скругления. Увеличьте Rv или уменьшите n.')
        self.check_section()

    @property
    def Rb(self):
        return self.Rm/math.cos(math.pi/self.n)

    @property
    def A(self):
        return 2*self.Rm

    @property
    def B(self):
        if self.n % 4 == 0:
            return self.A
        radius = self.Rv+self.s
        return 2*((self.Rm-radius)/math.cos(math.pi/self.n)+radius)

    @property
    def half_straight(self):
        return (self.Rm-self.Rv-self.s)*math.tan(math.pi/self.n)

    def profile(self):
        # Each corner centre is the intersection of two inward offsets
        # of the ideal polygon. Successive walls rotate by one central angle.
        a, d = self.Rm, self.half_straight
        r = self.Rv+self.s
        angle = math.tau/self.n

        def rotate(k, x, y):
            v = (k % self.n)*angle
            c, s = math.cos(v), math.sin(v)
            return x*c-y*s, x*s+y*c

        ledge = lap_ledge(a, self.P, self.s, self.L)
        segments = [Piece((a,self.P), (a,d))]
        for i in range(self.n):
            end = rotate(i+1,a,-d)
            center = rotate(i,a-r,d)
            segments.append(Piece(segments[-1].end,end,center,angle))
            other = rotate(i+1,a,d) if i+1 < self.n else ledge[0].start
            segments.append(Piece(end,other))
        return (*segments,*ledge)
