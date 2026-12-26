"""Read the two lower bevels from their actual corners, independent of wire order."""
from dataclasses import dataclass
import math

from ..cone_06.geometry import _read_rim
from ..cone_06.reader import measure_rims
from ..cylinder_04.reader import read_ridge
from .adapter import Leg


@dataclass(frozen=True)
class Measurement:
    D: float
    d: float
    H: float
    C1: float
    C2: float
    X: float
    B: float
    s: float
    L: float
    basis: str
    unfolded: bool
    stock: float
    shift: float
    fingerprint: tuple
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and self.stock is not None and self.shift is not None and all(
            getattr(self,k) is not None for k in Leg.dimensions)


def read_planes(lower,upper,shell,seam):
    top,slope = _read_rim(upper,shell,seam,True)
    if abs(slope)>1e-9:
        raise ValueError("Свободный торец должен быть перпендикулярен оси звена.")
    dx,dy = math.cos(math.radians(seam)),-math.sin(math.radians(seam))
    limit = shell.radius+shell.thickness*math.hypot(1.,shell.slope)
    corners = [x*dx+y*dy for line in lower for x,y,z in line]
    inner = [x for x in corners if abs(x)<limit]
    if (len(inner)!=2 or abs(inner[0]-inner[1])>.001
            or min(corners)>=-limit or max(corners)<=limit):
        raise ValueError("Не найдена линия пересечения двух срезов.")
    offset = sum(inner)/2
    def project(point):
        x,y,z = point
        return x*dx+y*dy-offset,y*dx-x*dy,z
    lines = [(project(a),project(b)) for a,b in lower]
    _,left,right,datum = read_ridge(lines,shell.height,limit-abs(offset))
    if datum>=top:
        raise ValueError("Проверьте положение основания тройника.")
    return dict(D=2*shell.radius_at(datum),d=2*shell.radius_at(top),H=top-datum,
                C1=left,C2=right,X=offset,B=seam)


def measure(doc,snapshot,record):
    return measure_rims(doc,snapshot,record,Leg(),read_planes,Measurement)
