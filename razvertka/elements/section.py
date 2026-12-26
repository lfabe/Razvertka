"""Tangent cross sections, ordered along the outer surface of the sheet."""
from dataclasses import dataclass
import math


Point = tuple[float, float]
TOL = .001


@dataclass(frozen=True)
class Piece:
    start: Point
    end: Point
    center: Point | None = None
    sweep: float = 0.  # Signed radians. The sheet is on the left.

    @property
    def arc(self):
        return self.center is not None

    @property
    def angle(self):
        return math.atan2(self.start[1]-self.center[1], self.start[0]-self.center[0])

    def radius_at(self, depth=0.):
        return math.dist(self.start, self.center)-math.copysign(depth, self.sweep)

    def length(self, depth=0.):
        if self.arc:
            return self.radius_at(depth)*abs(self.sweep)
        return math.dist(self.start, self.end)

    def tangent(self, t):
        if self.arc:
            angle = self.angle + self.sweep*t
            sign = math.copysign(1., self.sweep)
            return (-math.sin(angle)*sign, math.cos(angle)*sign)
        return tuple((y-x)/self.length() for x,y in zip(self.start,self.end))

    def point(self, t, depth=0.):
        if self.arc:
            angle = self.angle + self.sweep*t
            r = self.radius_at(depth)
            return self.center[0]+r*math.cos(angle), self.center[1]+r*math.sin(angle)
        x,y = self.tangent(0.)
        return self.start[0]+t*self.length()*x-depth*y, self.start[1]+t*self.length()*y+depth*x


def lap_ledge(x, y, thickness, width):
    """Jog out one thickness, ending on a straight lip oriented along +Y."""
    s = thickness
    angle = math.acos(.8)
    a = x, y-3*s
    b = x+.4*s, y-1.8*s
    c = x+s, y
    return (Piece(a,b,(x+2*s, a[1]),-angle),
            Piece(b,c,(x-2*s, y),angle),
            Piece(c,(x+s,y+width)))


def match_profile(expected, actual):
    """Pair each known piece to a single sketch item and preserve its original direction."""
    if len(expected) != len(actual):
        raise ValueError('Изменилось число участков профиля.')
    remaining = dict(enumerate(actual))
    order = []
    for seg in expected:
        matches = []
        for index, item in remaining.items():
            if seg.arc != item.arc:
                continue
            if seg.arc and not (math.dist(seg.center, item.center) <= TOL
                                and abs(seg.radius_at()-item.radius_at()) <= TOL
                                and abs(seg.length()-item.length()) <= TOL):
                continue
            # Endpoints and length alone also match the opposite half-circle.
            if (seg.arc and abs(seg.sweep)==math.pi
                    and math.dist(seg.point(.5),item.point(.5)) > TOL):
                continue
            for flip in (False,True):
                pair = (item.end,item.start) if flip else (item.start,item.end)
                if math.dist(seg.start,pair[0]) <= TOL and math.dist(seg.end,pair[1]) <= TOL:
                    matches.append((index, flip))
        if len(matches) != 1:
            raise ValueError('Не удалось сопоставить прямые и дуги профиля. Проверьте переход у шва.')
        order.append(matches[0])
        remaining.pop(matches[0][0])
    return order


def read_plane(lines, *, top, stock, left, right):
    """Return the actual height at left and signed incline of an oversize cut in ZX."""
    from .cylinder_02.reader import check_contour

    if len(lines)!=4 or not math.isfinite(stock) or stock<=0:
        raise ValueError('Проверьте длину заготовки и эскизы срезов.')
    points = [p for edge in lines for p in edge]
    if not all(abs(y)<=TOL and math.isfinite(x) and math.isfinite(z) for x,y,z in points):
        raise ValueError('Срез выходит из плоскости ZX.')
    a,b = min(x for x,y,z in points), max(x for x,y,z in points)
    if a>=left or b<=right:
        raise ValueError('Эскиз среза не перекрывает всю стенку с учётом нахлёста.')
    cutting, outside = (max,min) if top else (min,max)
    za,zb = (cutting(z for x,y,z in points if abs(x-limit)<=TOL) for limit in (a,b))
    close = outside(z for x,y,z in points)
    if (top and close>=min(0.,za,zb)) or (not top and close<=max(stock,za,zb)):
        raise ValueError('Проверьте замыкающую сторону эскиза среза.')
    check_contour(lines, [(a,0.,za),(b,0.,zb),(b,0.,close),(a,0.,close)])
    slope = (zb-za)/(b-a)
    z = za+(left-a)*slope
    if not all(TOL<h<stock-TOL for h in (z,z+(right-left)*slope)):
        raise ValueError('Плоскость среза выходит за пределы заготовки.')
    return z, math.degrees(math.atan(-slope if top else slope))
