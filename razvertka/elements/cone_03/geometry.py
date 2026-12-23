"""Outside elevations in the axial section of the steepest slope (ID 213)."""
from dataclasses import dataclass
import math

from geometry import Parameters
from ..cylinder_02.reader import check_contour


class SectionCone:
    """Common rolled stock and seam of a cone cut by an axial sketch."""

    @property
    def k(self):
        return math.tan(math.radians(self.angle/2))

    @property
    def step(self):
        return self.thickness*math.hypot(1., self.k)

    def radius(self, z):
        return self.diameter/2-self.k*z

    @property
    def shell(self):
        return Parameters.for_cone(self.diameter, 2*self.radius(self.stock), self.stock,
                                   self.thickness, self.lap)

    @property
    def direction(self):
        b = -math.radians(self.seam)
        return math.cos(b), math.sin(b)

    def contact(self, fraction, z):
        r = self.radius(z)
        a = fraction*self.lap/r
        return r*math.cos(a), r*math.sin(a), z

    def contact_joints(self):
        return ()

    def crest_angles(self):
        return ()

    def end(self, fraction):
        lo, hi = self.low, self.high
        for _ in range(52):
            x, y, z = self.contact(fraction, (lo+hi)/2)
            if z < self.plane(x, y):
                lo = z
            else:
                hi = z
        return self.contact(fraction, (lo+hi)/2)


@dataclass(frozen=True)
class ObliqueCone(SectionCone):
    diameter: float = 300.
    low: float = 160.
    high: float = 260.
    angle: float = 30.
    seam: float = 45.
    thickness: float = 2.
    lap: float = 6.
    extra: float = 0.  # Additional axial stock retained during editing.

    def __post_init__(self):
        if any(type(x) not in (float, int) or not math.isfinite(x) for x in vars(self).values()):
            raise ValueError("Параметры должны быть конечными числами.")
        if min(self.diameter, self.thickness, self.lap, self.low) <= 0:
            raise ValueError("Диаметр, высоты, толщина и нахлёст должны быть положительными.")
        if self.high-self.low <= .001:
            raise ValueError("H2 должна превышать H1 более чем на 0,001 мм.")
        if not 0 < self.angle < 180 or not 0 <= self.seam < 360:
            raise ValueError("Требуется 0° < A < 180° и 0° ≤ B < 360°.")
        if self.radius(self.high) <= 0:
            raise ValueError("Срез достигает вершины. Уменьшите H2 или угол A.")
        # Include the outer skin of the raised lip in both stock limits.
        if self.low-self.slope*self.step/(1-self.k*self.slope) <= .001:
            raise ValueError("Срез задевает основание. Увеличьте H1.")
        if self.stock-self.max_rim <= .001 or self.radius(self.stock) <= 0:
            raise ValueError("Нет запаса обечайки над срезом. Уменьшите H2 или угол A.")
        shell = self.shell
        # Bound the derivative along the free edge, whose azimuth varies with radius.
        if self.slope*self.k*math.hypot(1., self.lap/shell.R(self.high)) >= 1:
            raise ValueError("Слишком крутой срез у нахлёста. Уменьшите перепад высот.")

    @property
    def slope(self):
        return (self.high-self.low)/(self.radius(self.low)+self.radius(self.high))

    @property
    def axis(self):
        return self.low+self.slope*self.radius(self.low)

    @property
    def max_rim(self):
        return self.high+self.slope*self.step/(1+self.k*self.slope)

    @property
    def stock(self):
        return self.max_rim + max(2., self.thickness) + self.extra

    def plane(self, x, y):
        dx, dy = self.direction
        return self.axis+self.slope*(x*dx+y*dy)

    def rim_height(self, theta):
        gradient = self.slope*math.cos(theta+math.radians(self.seam))
        return (self.axis+gradient*self.diameter/2)/(1+self.k*gradient)

    cut_name = "Косой срез конуса"
    face_sides = {1}

    def face_side(self, point, normal):
        x, y, z = point
        nx, ny, nz = normal
        dx, dy = self.direction
        if (abs(z-self.plane(x, y)) > .001 or
                math.hypot(nx+nz*dx*self.slope, ny+nz*dy*self.slope) >= 1e-6):
            raise ValueError("Положение косого среза конуса")
        return 1

    def contour(self):
        r = self.diameter/2+2*self.step+5.
        # ICutExtrusion.Cut=False retains the material inside the closed wire.
        bottom = min(0., self.axis-r*self.slope)-5.
        dx, dy = self.direction
        return [(t*dx, t*dy, z) for t, z in
                ((-r, self.axis-r*self.slope), (r, self.axis+r*self.slope), (r, bottom), (-r, bottom))]


def flat_section(p, theta):
    return _flat_point(p, theta, p.rim_height(theta))


def flat_base(p, theta):
    return _flat_point(p, theta, 0.)


def _flat_point(p, theta, z):
    """Develop the outside rim on the main arc from the fixed seam generator."""
    alpha = math.radians(p.angle/2)
    sin, cos = math.sin(alpha), math.cos(alpha)
    base = (p.diameter-p.thickness*cos)/(2*sin)
    rho = base-z/cos
    along = base-rho*math.cos(theta*sin)
    return p.diameter/2-along*sin, rho*math.sin(theta*sin), along*cos


def flat_azimuth(p, point):
    """Recover the generator azimuth from a point on the developed main wall."""
    alpha = math.radians(p.angle/2)
    sin, cos = math.sin(alpha), math.cos(alpha)
    x, y, z = point
    base = (p.diameter-p.thickness*cos)/(2*sin)
    radial = base-((p.diameter/2-x)*sin+z*cos)
    angle = math.atan2(y, radial)
    if angle < -1e-9:
        angle += math.tau
    return angle/sin


def rim_error(p, point):
    """Compare at the observed polar angle. API7 uses a spline for the developed cut."""
    return math.dist(point, flat_section(p, flat_azimuth(p, point)))


def read_plane(lines, shell):
    """Recover both elevations from the actual inclined segment, not its extended ends."""
    inclined = [(a, b) for a, b in lines if abs(a[2]-b[2]) > .001 and math.dist(a[:2], b[:2]) > .001]
    if len(lines) != 4 or len(inclined) != 1:
        raise ValueError("Не найдена единственная наклонная сторона среза.")
    a, b = sorted(inclined[0], key=lambda p: p[2])
    span = math.dist(a[:2], b[:2])
    dx, dy = (b[0]-a[0])/span, (b[1]-a[1])/span
    left = a[0]*dx + a[1]*dy
    bottom = min(p[2] for line in lines for p in line)
    limit = shell.R(0)+shell.radial_step()
    if (abs(a[0]*dy-a[1]*dx) > .001 or left >= -limit or left+span <= limit
            or bottom >= min(0., a[2])):
        raise ValueError("Вырез должен перекрывать всю обечайку.")
    check_contour(lines, [a, b, (*b[:2], bottom), (*a[:2], bottom)])
    slope = (b[2]-a[2])/span
    axis = a[2]-left*slope
    if slope*shell.k >= 1:
        raise ValueError("Секущая плоскость не пересекает обе образующие.")
    low = (axis-slope*shell.R(0))/(1-slope*shell.k)
    high = (axis+slope*shell.R(0))/(1+slope*shell.k)
    seam = -math.degrees(math.atan2(dy, dx)) % 360.
    return low, high, 0. if 360.-seam < 1e-9 else seam
