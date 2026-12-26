"""Recover the actual flat oval cross section from sketch and sheet parameters."""
from dataclasses import dataclass

from ..section import match_profile
from ..section_reader import measure_section, read_wall
from .geometry import FlatOval


def read_section(edges, thickness, bottom, top, stock):
    if len(edges)!=8:
        raise ValueError('Проверьте число участков профиля.')
    width, values = read_wall(edges,thickness,bottom,top,stock)
    # Endpoints are tangencies. End extrema lie within the two half circles.
    d = max(point[1] for edge in edges for point in (edge.start,edge.end))
    geometry = FlatOval(A=width, B=width+2*d, **values)
    match_profile(geometry.profile(),edges)
    return geometry


@dataclass(frozen=True)
class Measurement:
    A: float | None
    B: float | None
    H: float | None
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
            self.A,self.B,self.H,self.s,self.L,self.P,self.C1,self.C2,self.shift)


def measure(snapshot,record):
    from .adapter import FlatOvalPipe
    return measure_section(snapshot, record, FlatOvalPipe, read_section, Measurement)
