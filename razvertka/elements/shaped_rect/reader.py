"""Recover the actual rectangular cross section from sketch and sheet parameters."""
from dataclasses import dataclass
import math

from ..section import match_profile
from ..section_reader import measure_section, read_wall
from .geometry import Rectangle


def read_section(edges, thickness, bottom, top, stock):
    if len(edges)!=12:
        raise ValueError('Проверьте число участков профиля.')
    width, values = read_wall(edges,thickness,bottom,top,stock)
    b = max(point[1] for edge in edges for point in (edge.start,edge.end))
    corners = [edge for edge in edges if edge.arc and abs(abs(edge.sweep)-math.pi/2)<1.e-8
               and min(edge.start[0],edge.end[0]) < 0.]
    if not corners:
        raise ValueError('Проверьте скругления углов.')
    geometry = Rectangle(A=width, B=2*b, Rv=corners[0].radius_at()-thickness, **values)
    match_profile(geometry.profile(),edges)
    return geometry


@dataclass(frozen=True)
class Measurement:
    A: float | None
    B: float | None
    H: float | None
    Rv: float | None
    s: float | None
    L: float | None
    P: float | None
    C1: float | None
    C2: float | None
    basis: str
    unfolded: bool
    changes: dict
    errors: dict
    shift: float | None

    @property
    def complete(self):
        return not self.errors and None not in (
            self.A,self.B,self.H,self.Rv,self.s,self.L,self.P,self.C1,self.C2,self.shift)


def measure(snapshot,record):
    from .adapter import RectangularPipe
    return measure_section(snapshot, record, RectangularPipe, read_section, Measurement)
