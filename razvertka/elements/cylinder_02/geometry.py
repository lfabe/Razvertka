"""Plane and seam of a round pipe with one oblique end, in millimetres."""
from dataclasses import dataclass
import math

from razvertka.elements.cylinder_01.geometry import CylinderGeometry


def rotate(point, radians):
    x, y = point
    c, s = math.cos(radians), math.sin(radians)
    return x*c-y*s, x*s+y*c


class RotatedShell(CylinderGeometry):
    def profile(self):
        arcs = super().profile()
        for arc in arcs:
            for key in ("center", "start", "end"):
                arc[key] = rotate(arc[key], math.radians(self.seam_angle))
            for key in ("start_deg", "end_deg"):
                arc[key] = (arc[key]+self.seam_angle) % 360
        return arcs


@dataclass(frozen=True)
class Oblique(RotatedShell):
    angle: float = 30.
    seam_angle: float = 180.

    def __post_init__(self):
        super().__post_init__()
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (self.angle, self.seam_angle)):
            raise ValueError("Укажите конечные значения углов A и B.")
        if not 0 < self.angle < 90:
            raise ValueError("Для косого среза задайте 0° < A < 90°. Для прямого выберите тип 1.")
        if not 0 <= self.seam_angle < 360:
            raise ValueError("Задайте положение шва от 0° до 360° без верхней границы.")
        if self.diameter*self.slope <= .001:
            raise ValueError("Разность высот должна превышать 0,001 мм. Увеличьте A или выберите тип 1.")
        if self.low <= .001:
            raise ValueError("Срез достигает основания. Увеличьте H или уменьшите A.")
        # Include the lifted lip and both transitions, not just the nominal wall.
        left = -self.diameter/2
        for arc in self.profile():
            left = min(left, arc["start"][0], arc["end"][0])
            if (180 - arc["start_deg"]) % 360 <= arc["sweep_deg"]:
                left = min(left, arc["center"][0] - arc["radius"])
        if self.height_at(left) <= .001:
            raise ValueError("Срез пересекает основание у нахлёста. Измените H, A или B.")

    @property
    def slope(self):
        return math.tan(math.radians(self.angle))

    @property
    def low(self):
        return self.height - self.diameter*self.slope

    @property
    def stock(self):
        # The straight rim stays at Z=stock. Remove material from the sketch
        # end to avoid merging the contacting faces in KOMPAS v24.
        return self.height + self.thickness*self.slope + 5.

    def height_at(self, x):
        return self.height - (self.diameter/2-x)*self.slope

    @property
    def ends(self):
        b = math.radians(self.seam_angle)
        r = self.diameter/2
        return tuple(self.height_at(r*math.cos(t)) for t in (b, b+self.lap/r))

    def contour(self, *, remove=False):
        """Close the same cutting line around either the retained sheet or the waste."""
        extent = self.diameter/2 + self.thickness + 10.
        left, right = (self.stock-self.height_at(x) for x in (-extent, extent))
        end = min(0., right)-5. if remove else self.stock+self.diameter+extent*self.slope
        return [(-extent, left), (extent, right), (extent, end), (-extent, end)]
