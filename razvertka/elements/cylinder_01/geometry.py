"""A straight extruded shell. The fourth arc ends exactly at the requested lap."""
from dataclasses import dataclass
import math

from geometry import shell_profile


@dataclass(frozen=True)
class CylinderGeometry:
    # Zero slope and unit generatrix factor for the shared view projection.
    k = 0.
    s = 1.
    diameter: float = 300.
    height: float = 400.
    thickness: float = 2.
    lap: float = 6.

    def __post_init__(self):
        if not all(type(x) in (int, float) and math.isfinite(x) and x > 0
                   for x in (self.diameter, self.height, self.thickness, self.lap)):
            raise ValueError("Введите положительные размеры цилиндра в миллиметрах.")
        if self.thickness >= self.diameter * (1 - math.cos(math.atan(self.q))):
            raise ValueError("Для перехода у шва увеличьте диаметр или уменьшите толщину.")
        if self.lap >= math.pi * self.diameter / 8:
            raise ValueError(f"Задайте нахлёст меньше {math.pi*self.diameter/8:.6g} мм.")

    @property
    def stock(self):
        return self.height

    @property
    def q(self):
        return .35 if self.diameter * (1 - math.cos(math.atan(.35))) > self.thickness else .5

    @property
    def lead_degrees(self):
        return math.degrees(2 * self.lap / self.diameter)

    def R(self, z):
        return self.diameter / 2

    def radial_step(self, clearance=0.):
        return self.thickness + clearance

    def profile(self):
        return shell_profile(self)

    @property
    def blank_length(self):
        # K=0.50. The two transition radii have equal sweeps and opposite
        # offsets, leaving s*t extra length. L is measured on the contact
        # circle, while the outer lip's neutral radius is larger by s/2.
        d, s = self.diameter, self.thickness
        return math.pi * (d - s) + s * math.atan(self.q) + self.lap * (1 + s / d)
