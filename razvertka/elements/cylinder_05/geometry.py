"""Map the inclined cylinder to its normal section and back, in mm."""
from dataclasses import dataclass
import math

from razvertka.elements.cylinder_02.geometry import RotatedShell, rotate


def world_point(inclination, u, v, w):
    x, z = rotate((u, w), math.radians(inclination-90.))
    return x, v, z


def local_point(inclination, x, y, z):
    u, w = rotate((x, z), math.radians(90.-inclination))
    return u, y, w


def allowance(limit, slope):
    return limit*abs(slope)+5.


@dataclass(frozen=True)
class Inclined(RotatedShell):
    inclination: float = 75.
    upper: float = 35.
    lower: float = 10.
    seam_angle: float = 0.
    shift: float = 0.
    surplus: float = 0.  # Extra stock beyond the upper cut, measured on edit.

    def __post_init__(self):
        super().__post_init__()
        for key, deg in (("A", self.inclination), ("C1", self.upper),
                         ("C2", self.lower), ("B", self.seam_angle)):
            if type(deg) not in (int, float) or not math.isfinite(deg):
                raise ValueError(f"Введите конечное число в поле «{key}».")
        if not 0 < self.inclination <= 90:
            raise ValueError("Задайте наклон оси 0° < A ≤ 90°.")
        if not 0 <= self.upper < 90:
            raise ValueError("Задайте угол верхнего среза 0° ≤ C1 < 90°.")
        if not 0 <= self.lower < self.inclination:
            raise ValueError("Нижний срез должен пересекать ось. Задайте 0° ≤ C2 < A.")
        if not 0 <= self.seam_angle < 360:
            raise ValueError("Задайте положение шва 0° ≤ B < 360°.")
        if (90.-self.inclination+self.lower >= 90 or not math.isfinite(self.stock)
                or math.ulp(self.stock) > .001):
            raise ValueError("Проверьте размеры и наклон оси. Недостаточная точность построения.")
        if self.low <= .001:
            raise ValueError("Срезы сходятся. Увеличьте H или уменьшите углы срезов.")
        # The gap decreases towards +U. Include extrema on the lifted lip
        # and both transition arcs, not only the nominal outside diameter.
        for arc in self.profile():
            right = max(arc["start"][0], arc["end"][0])
            if (-arc["start_deg"]) % 360 <= arc["sweep_deg"]:
                right = max(right, arc["center"][0]+arc["radius"])
            if self.gap(right) <= .001:
                raise ValueError("Срезы сходятся у нахлёста. Измените B или увеличьте H.")

    @property
    def axis_length(self):
        return self.height/math.sin(math.radians(self.inclination))

    @property
    def offset(self):
        return self.axis_length*math.cos(math.radians(self.inclination))

    @property
    def slopes(self):
        tilt = 90.-self.inclination
        return math.tan(math.radians(self.upper-tilt)), math.tan(math.radians(self.lower+tilt))

    @property
    def origin(self):
        return allowance(self.diameter/2+self.thickness, self.slopes[1])+self.shift

    @property
    def stock(self):
        return (self.origin+self.axis_length
                + allowance(self.diameter/2+self.thickness, self.slopes[0])+self.surplus)

    def world(self, u, v, w):
        return world_point(self.inclination, u, v, w)

    def local(self, x, y, z):
        return local_point(self.inclination, x, y, z)

    def limits(self, u):
        t1, t2 = self.slopes
        return self.origin+u*t2, self.origin+self.axis_length-u*t1

    def gap(self, u):
        return self.axis_length-u*sum(self.slopes)

    @property
    def low(self):
        return self.gap(self.diameter/2)

    def contact(self, fraction):
        r = self.diameter/2
        return rotate((r, 0.), math.radians(self.seam_angle)+fraction*self.lap/r)

    @property
    def ends(self):
        return tuple(self.gap(self.contact(i)[0]) for i in (0, 1))

    def contour(self, upper):
        # A closed retaining contour in the global ZX plane. Its other
        # three edges clear the stock even for horizontal cut planes.
        extent = self.diameter/2+self.thickness+10.
        left = -extent
        right = self.world(0, 0, self.stock)[0]+extent
        x0, _, z0 = self.world(0, 0, self.limits(0)[int(upper)])
        slope = math.tan(math.radians(-self.upper if upper else self.lower))
        rim = [(x, 0., z0+(x-x0)*slope) for x in (left, right)]
        if upper:
            end = min(-extent, rim[1][2])-extent
        else:
            end = max(self.stock+extent, rim[1][2])+extent
        return rim + [(right, 0., end), (left, 0., end)]
