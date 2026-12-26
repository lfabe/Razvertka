"""Straight rectangular tube. A and B are outside spans, Rv is the inside bend radius."""
from dataclasses import dataclass, fields
import math

from ..section import Piece, TOL, lap_ledge


@dataclass(frozen=True)
class Rectangle:
    A: float
    B: float
    H: float
    s: float
    L: float
    Rv: float
    P: float
    C1: float
    C2: float
    shift: float = 0.

    def __post_init__(self):
        for item in fields(self):
            value = getattr(self, item.name)
            if type(value) not in (int,float) or not math.isfinite(value):
                raise ValueError(f'Укажите конечное число в поле {item.name}.')
        if min(self.s, self.L, self.Rv, self.H) <= TOL:
            raise ValueError('Задайте положительные толщину, нахлёст, высоту и внутренний радиус.')
        if max(abs(self.C1), abs(self.C2)) >= 90.:
            raise ValueError('Для каждого торца задайте угол между −90° и 90°, исключая границы.')
        if min(self.A, self.B)-2*(self.Rv+self.s) <= TOL:
            raise ValueError('Уменьшите радиус Rv. Между скруглениями нужна прямая стенка.')
        lo, hi = self.range_p
        if not lo+TOL < self.P < hi-TOL:
            if hi-lo <= 2*TOL:
                raise ValueError('На стенке B не хватает места для полки и перехода. Увеличьте B.')
            raise ValueError(f'Шов выходит на скругление. Задайте P в пределах {lo:g} < P < {hi:g} мм.')
        if self.low <= TOL:
            raise ValueError('Срезы пересекаются на стенке или выступе шва. Увеличьте H.')
        if (self.datum <= TOL or self.datum+(self.A+self.s)*self.slopes[1] <= TOL
                or not all(map(math.isfinite,(self.low,self.stock,self.blank_length)))):
            raise ValueError('Не хватает запаса листа под срез или размер слишком велик.')

    @property
    def thickness(self):
        return self.s

    @property
    def cut_depth(self):
        return self.B + 2*self.s

    @property
    def range_p(self):
        length = self.B/2-self.Rv-self.s
        return -length+3*self.s, length-self.L

    @property
    def slopes(self):
        return math.tan(math.radians(self.C1)), math.tan(math.radians(self.C2))

    @property
    def datum(self):
        return 5.+self.shift+max(0.,-(self.A+self.s)*self.slopes[1])

    @property
    def stock(self):
        return self.datum+self.H+5.+max(0.,-(self.A+self.s)*self.slopes[0])

    @property
    def low(self):
        return min(self.H, self.height_at(self.A/2+self.s))

    @property
    def blank_length(self):
        return math.fsum(seg.length(self.s/2) for seg in self.profile())

    def limits(self, x):
        top, bottom = self.slopes
        span = x+self.A/2
        return self.datum+bottom*span, self.datum+self.H-top*span

    def height_at(self, x):
        return self.H-(x+self.A/2)*sum(self.slopes)

    def contour(self, top):
        side = self.A/2+self.s+5.
        start, end = self.limits(-side)[int(top)], self.limits(side)[int(top)]
        # With Cut=False the extrusion keeps the interior of the sketch.
        close = min(0.,start,end)-5. if top else max(self.stock,start,end)+5.
        return [(-side,0.,start),(side,0.,end),(side,0.,close),(-side,0.,close)]

    def contact(self, t):
        return self.A/2, self.P+t*self.L

    def profile(self):
        a,b,r = self.A/2, self.B/2, self.Rv+self.s
        d,e = a-r,b-r
        q = math.pi/2
        ledge = lap_ledge(a,self.P,self.s,self.L)
        return (Piece((a,self.P),(a,e)),
                Piece((a,e),(d,b),(d,e),q),
                Piece((d,b),(-d,b)),
                Piece((-d,b),(-a,e),(-d,e),q),
                Piece((-a,e),(-a,-e)),
                Piece((-a,-e),(-d,-b),(-d,-e),q),
                Piece((-d,-b),(d,-b)),
                Piece((d,-b),(a,-e),(d,-e),q),
                Piece((a,-e),ledge[0].start),
                *ledge)
