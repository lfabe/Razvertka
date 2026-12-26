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
