"""Infer the number of sides before matching every measured arc and line."""
from dataclasses import dataclass

from ..section import match_profile
from ..section_reader import measure_section, read_wall
from .geometry import Polygon, count


def read_section(edges, thickness, bottom, top, stock):
    n = count((len(edges)-4)/2)
    span, values = read_wall(edges, thickness, bottom, top, stock)
    corners = [seg for seg in edges if seg.arc and seg.center[0] < 0.]
    if not corners:
        raise ValueError('Нет скруглений на противоположных гранях.')
    geometry = Polygon(n=n, Rm=span/2, Rv=corners[0].radius_at()-thickness, **values)
    match_profile(geometry.profile(), edges)
    return geometry


@dataclass(frozen=True)
class Measurement:
    R: float | None
    n: int | None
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
            self.R,self.n,self.H,self.Rv,self.s,self.L,self.P,self.C1,self.C2,self.shift)


def measure(snapshot,record):
    from .adapter import PolygonPipe
    return measure_section(snapshot, record, PolygonPipe, read_section, Measurement)
