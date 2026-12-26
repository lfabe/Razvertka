"""Straight rectangular tube. A and B are outside spans, Rv is the inside bend radius."""
from dataclasses import dataclass
import math

from ..straight_section import StraightSection
from ..section import Piece, TOL, lap_ledge


@dataclass(frozen=True)
class Rectangle(StraightSection):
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
        self.check_dimensions()
        if min(self.A, self.B)-2*(self.Rv+self.s) <= TOL:
            raise ValueError('Уменьшите радиус Rv. Между скруглениями нужна прямая стенка.')
        self.check_section()

    @property
    def half_straight(self):
        return self.B/2-self.Rv-self.s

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
