"""ID 214. Two inclined half-planes meet on the diameter at height H."""
from dataclasses import dataclass
import math

from ..cone_03.geometry import SectionCone
from ..cylinder_04.reader import read_ridge


@dataclass(frozen=True)
class RidgeCone(SectionCone):
    diameter: float = 300.
    height: float = 260.
    angle: float = 30.
    left: float = 25.
    right: float = 35.
    seam: float = 45.
    thickness: float = 2.
    lap: float = 6.
    extra: float = 0.

    def __post_init__(self):
        if any(type(v) not in (float, int) or not math.isfinite(v) for v in vars(self).values()):
            raise ValueError("Параметры должны быть конечными числами.")
        if min(self.diameter, self.height, self.thickness, self.lap) <= 0:
            raise ValueError("Размеры, толщина и нахлёст должны быть положительными.")
        if not 0 < self.angle < 180 or not 0 <= self.seam < 360:
            raise ValueError("Требуется 0° < A < 180° и 0° ≤ B < 360°.")
        if not (0 <= self.left < 90 and 0 <= self.right < 90 and self.left+self.right > 0):
            raise ValueError("Углы C1 и C2 задайте от 0° до 90° без 90°. Хотя бы один должен быть положительным.")
        if self.stock-self.height <= .001 or self.radius(self.stock) <= 0:
            raise ValueError("Недостаточно места над срезами. Уменьшите H или угол A.")
        steep = max(self.slopes)
        # Both planes must clear the base, including the raised outer skin.
        if self.height-steep*(self.diameter/2+self.step) <= .001:
            raise ValueError("Срез задевает основание. Увеличьте H или уменьшите C1 и C2.")
        if any(0 < t*self.radius(self.height) <= .001 for t in self.slopes):
            raise ValueError("Перепад каждого наклонного участка должен превышать 0,001 мм.")
        # Ensure one intersection even on the free edge whose azimuth varies with z.
        if steep*self.k*math.hypot(1., self.lap/self.shell.R(self.height)) >= 1:
            raise ValueError("Слишком крутой срез у нахлёста. Уменьшите углы срезов.")

    @property
    def slopes(self):
        return math.tan(math.radians(self.left)), math.tan(math.radians(self.right))

    @property
    def high(self):
        return self.height

    @property
    def stock(self):
        return self.height+max(2., self.thickness)+self.extra

    @property
    def low(self):
        t = max(self.slopes)
        return (self.height-t*self.diameter/2)/(1-t*self.k)

    def drop(self, u):
        left, right = self.slopes
        return max(-u*left, u*right)

    def plane(self, x, y):
        dx, dy = self.direction
        return self.height-self.drop(x*dx+y*dy)

    def rim_height(self, theta):
        gradient = self.drop(math.cos(theta+math.radians(self.seam)))
        return (self.height-gradient*self.diameter/2)/(1-self.k*gradient)

    def crest_angles(self):
        """Only the main arc, excluding the transition into the raised lip."""
        span = math.tau-2*math.atan(self.shell.q)
        angles = (math.radians(b-self.seam) % math.tau for b in (90, 270))
        return sorted(t for t in angles if 0 < t < span)

    def contact_joints(self):
        fractions = ((math.radians(b-self.seam) % math.tau)*self.radius(self.height)/self.lap
                     for b in (90, 270))
        return tuple(f for f in fractions if 0 < f < 1)

    cut_name = "Левый и правый срезы конуса"
    face_sides = {-1, 1}

    def face_side(self, point, normal):
        x, y, z = point
        nx, ny, nz = normal
        dx, dy = self.direction
        u = x*dx+y*dy
        left, right = self.slopes
        for side, slope in ((-1, left), (1, -right)):
            if (side*u >= -.001 and abs(z-self.height-slope*u) <= .001 and
                    math.hypot(nx+nz*slope*dx, ny+nz*slope*dy) < 1e-6):
                return side
        raise ValueError("Грань среза не совпадает с заданной секущей плоскостью.")

    def contour(self):
        r = self.diameter/2+2*self.step+5.
        bottom = min(0., self.height-r*max(self.slopes))-5.
        dx, dy = self.direction
        rim = [(u, self.height-self.drop(u)) for u in (-r, 0., r)]
        return [(u*dx, u*dy, z) for u,z in rim+[(r,bottom),(-r,bottom)]]


def read_section(lines, shell, seam):
    """Project onto the oriented sketch. Rotation by 180° swaps the two slopes."""
    dx, dy = math.cos(math.radians(seam)), -math.sin(math.radians(seam))
    # The cylindrical sketch uses a downward axis from the top of the stock.
    local = [tuple((x*dx+y*dy, y*dx-x*dy, shell.height-z) for x,y,z in line) for line in lines]
    height, left, right, _ = read_ridge(local, shell.height, shell.R(0)+shell.radial_step())
    return height, left, right
