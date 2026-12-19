"""Two planes in the folded shell. Z increases from the upper to the lower end."""
from dataclasses import dataclass
import math

from razvertka.elements.cylinder_02.geometry import RotatedShell, rotate


def allowance(thickness, slope):
    return 5. + thickness*slope


@dataclass(frozen=True)
class DoubleCut(RotatedShell):
    angle: float = 30.
    lower_angle: float = 15.
    rotation: float = 0.
    seam_angle: float = 180.
    shift: float = 0.  # Measured from the model, never a user input.

    def __post_init__(self):
        super().__post_init__()
        for key, deg in (("A1", self.angle), ("A2", self.lower_angle),
                         ("A3", self.rotation), ("B", self.seam_angle)):
            if type(deg) not in (float, int) or not math.isfinite(deg):
                raise ValueError(f"Укажите конечное значение угла {key}.")
            if key in ("A1", "A2"):
                if not 0 < deg < 90 or self.diameter*math.tan(math.radians(deg)) <= .001:
                    raise ValueError(f"Задайте 0° < {key} < 90° с перепадом более 0,001 мм.")
            elif not 0 <= deg < 360:
                raise ValueError(f"Задайте 0° ≤ {key} < 360°.")
        if self.low <= .001:
            raise ValueError("Срезы пересекаются или слишком близки. Увеличьте H.")
        # The gap is affine in X,Y. On each circular arc its minimum is
        # at an endpoint or at the radial direction opposite its gradient.
        gx, gy = self.gradient
        direction = math.degrees(math.atan2(-gy, -gx))
        for arc in self.profile():
            points = [arc["start"], arc["end"]]
            if (direction-arc["start_deg"]) % 360 <= arc["sweep_deg"]:
                dx, dy = rotate((arc["radius"], 0), math.radians(direction))
                x, y = arc["center"]
                points.append((x+dx, y+dy))
            if min(self.gap(x, y) for x, y in points) <= .001:
                raise ValueError("Срезы сходятся у нахлёста. Увеличьте H или измените B.")

    @property
    def slopes(self):
        return math.tan(math.radians(self.angle)), math.tan(math.radians(self.lower_angle))

    @property
    def gradient(self):
        a, b = self.slopes
        x, y = rotate((b, 0.), math.radians(self.rotation))
        return a+x, y

    @property
    def low(self):
        return self.height - self.diameter/2*(sum(self.slopes)+math.hypot(*self.gradient))

    @property
    def margin(self):
        return allowance(self.thickness, self.slopes[0]) + self.shift

    @property
    def stock(self):
        return self.margin + self.height + allowance(self.thickness, self.slopes[1])

    def limits(self, x, y):
        r = self.diameter/2
        a, b = self.slopes
        u, _ = rotate((x, y), -math.radians(self.rotation))
        return self.margin+(r-x)*a, self.margin+self.height-(r-u)*b

    def gap(self, x, y):
        upper, lower = self.limits(x, y)
        return lower-upper

    def contact(self, fraction):
        radius = self.diameter/2
        t = math.radians(self.seam_angle) + fraction*self.lap/radius
        return rotate((radius, 0.), t)

    @property
    def ends(self):
        return tuple(self.gap(*self.contact(i)) for i in (0, 1))

    def contour(self, lower):
        extent = self.diameter/2 + self.thickness + 10.
        phi = math.radians(self.rotation) if lower else 0.
        rim = []
        for u in (-extent, extent):
            x, y = rotate((u, 0.), phi)
            rim.append((x, y, self.limits(x, y)[int(lower)]))
        levels = [point[2] for point in rim]
        edge = min(0., *levels)-extent if lower else max(self.stock, *levels)+extent
        return rim + [(x, y, edge) for x, y, _ in reversed(rim)]
