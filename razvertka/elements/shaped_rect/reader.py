"""Recover the actual rectangular cross section from sketch and sheet parameters."""
from dataclasses import dataclass
import math

from ..section import TOL, match_profile, read_plane
from .geometry import Rectangle


def read_section(edges, thickness, bottom, top, stock):
    if len(edges)!=12 or not math.isfinite(thickness) or thickness<=TOL:
        raise ValueError('Проверьте толщину и состав профиля.')
    endpoints = [p for edge in edges for p in (edge.start,edge.end)]
    a = -min(x for x,y in endpoints)
    b = max(y for x,y in endpoints)
    corners = [edge for edge in edges if edge.arc and abs(abs(edge.sweep)-math.pi/2)<1.e-8
               and min(edge.start[0],edge.end[0]) < 0.]
    ledge = [edge for edge in edges if not edge.arc and
             all(abs(p[0]-a-thickness)<=TOL for p in (edge.start,edge.end))]
    if not corners or len(ledge)!=1:
        raise ValueError('Не подтверждены скругления и полка шва.')
    low,high = sorted((ledge[0].start[1],ledge[0].end[1]))
    limits = dict(stock=stock,left=-a,right=a+thickness)
    z1,c1 = read_plane(top,top=True,**limits)
    z2,c2 = read_plane(bottom,top=False,**limits)
    h = z1-z2
    shift = z2-5.-max(0.,-(2*a+thickness)*math.tan(math.radians(c2)))
    geometry = Rectangle(A=2*a, B=2*b, H=h, s=thickness, L=high-low,
                         Rv=corners[0].radius_at()-thickness, P=low, C1=c1, C2=c2, shift=shift)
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
    from razvertka.kompas_v24.section import read_model
    from .adapter import RectangularPipe
    saved = dict(record.input,L=record.seam['width'])
    values = dict.fromkeys(RectangularPipe.dimensions)
    shift = None
    basis = saved['basis']
    changes,errors = {},{}
    try:
        p = read_model(snapshot,read_section)
        shift = p.shift
        for k in values:
            value = getattr(p,k)
            if k in ('A','B') and basis=='inner':
                value -= 2*p.s
            values[k] = value
            if abs(value-saved[k])>TOL:
                changes[k] = saved[k],value
    except Exception as exc:
        errors['model'] = str(exc) or 'Не удалось прочитать профиль и торцы патрубка.'
    return Measurement(**values,basis=basis,unfolded=snapshot.unfolded,changes=changes,errors=errors,shift=shift)
