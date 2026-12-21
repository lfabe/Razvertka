"""Read both slopes from the oriented axial sketch, including manual edits."""
from dataclasses import dataclass

from ..cone_03.reader import measure_section
from .adapter import Cone4
from .geometry import read_section


@dataclass(frozen=True)
class Measurement:
    D: float
    H: float
    A: float
    C1: float
    C2: float
    B: float
    s: float
    L: float
    basis: str
    unfolded: bool
    stock: float
    fingerprint: tuple
    changes: dict
    errors: dict

    @property
    def complete(self):
        return not self.errors and self.stock is not None and all(
            getattr(self, key) is not None for key in Cone4.dimensions)


def read_dimensions(lines, body, angle, direction):
    if not direction:
        raise ValueError("Изменено направление опорной плоскости срезов.")
    seam = (-angle) % 360.
    if 360.-seam < 1e-9:
        seam = 0.
    height, left, right = read_section(lines, body, seam)
    return dict(H=height, C1=left, C2=right, B=seam)


def _section(lines, body, com, roles):
    plane = com.query(roles["sectionPlane"], "IPlane3DByAngle")
    return read_dimensions(lines, body, plane.Angle, plane.Direction)


def measure(doc, snapshot, record):
    return measure_section(doc, snapshot, record, Cone4, Measurement, _section)
