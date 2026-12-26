"""Flat oval with tangent semicircles and a jog on the right wall."""
from dataclasses import dataclass
import math

from ..section import Piece, TOL, lap_ledge
from ..straight_section import StraightSection


@dataclass(frozen=True)
class FlatOval(StraightSection):
    A: float
    B: float
    H: float
    s: float
    L: float
    P: float
    C1: float
    C2: float
    shift: float = 0.

    def __post_init__(self):
        self.check_dimensions()
        if self.Rv<=TOL:
            raise ValueError('Для полуокружностей ширина A должна превышать двойную толщину.')
        if self.B-self.A<=TOL:
            raise ValueError('Размер B должен быть больше ширины A. Для шва нужна прямая стенка.')
        self.check_section()

    @property
    def Rv(self):
        return self.A/2-self.s

    @property
    def half_straight(self):
        return (self.B-self.A)/2

    def profile(self):
        r,d = self.A/2,self.half_straight
        ledge = lap_ledge(r,self.P,self.s,self.L)
        return (Piece((r,self.P),(r,d)),
                Piece((r,d),(-r,d),(0.,d),math.pi),
                Piece((-r,d),(-r,-d)),
                Piece((-r,-d),(r,-d),(0.,-d),math.pi),
                Piece((r,-d),ledge[0].start),
                *ledge)
