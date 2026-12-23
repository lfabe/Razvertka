"""ID 216. Work in the cone frame with the seam generator at azimuth zero."""
from dataclasses import dataclass
import math

from ..cone_03.geometry import SectionCone, _flat_point, flat_azimuth
from ..cylinder_02.reader import check_contour


@dataclass(frozen=True)
class TiltedCone(SectionCone):
    bottom: float = 400.
    top: float = 200.
    height: float = 300.
    tilt: float = 30.       # E from the lower section normal
    opening: float = 60.    # F between section normals
    seam: float = 180.
    thickness: float = 2.
    lap: float = 6.
    extra: float = 0.
    shift: float = 0.

    cut_name = "Верхний торец наклонного конуса"

    def __post_init__(self):
        if any(type(x) not in (float, int) or not math.isfinite(x) for x in vars(self).values()):
            raise ValueError("Все размеры и углы должны быть конечными числами.")
        if not self.bottom > self.top > 0 or min(self.height, self.thickness, self.lap) <= 0:
            raise ValueError("Требуются D > d > 0, положительные H, s и L.")
        if not 0 <= self.seam < 360 or not 0 <= self.tilt < 90:
            raise ValueError("Задайте 0° ≤ B < 360° и 0° ≤ E < 90°.")
        if self.opening < 0 or abs(self.opening-self.tilt) >= 90:
            raise ValueError("F должен быть неотрицательным, разность F и E по модулю меньше 90°.")
        m0, m1 = self.slopes
        steep = max(abs(m0), abs(m1))
        if not self.k > 0 or self.k*steep >= 1:
            raise ValueError("Секущая плоскость не замыкает торец. Уменьшите углы или увеличьте H.")
        if self.axial-abs(m1-m0)*self.extent <= .001:
            raise ValueError("Плоскости пересекаются на заготовке. Увеличьте H или уменьшите F.")
        if (self.margin+min(self.extra, self.shift) <= .001 or
                self.stock <= 0 or self.radius(self.stock) <= 0):
            raise ValueError("Недостаточно запаса обечайки у торцов.")
        shell = self.shell
        if self.k*steep*math.hypot(1., self.lap/shell.R(self.stock)) >= 1:
            raise ValueError("Слишком крутой срез у нахлёста.")

    @property
    def axial(self):
        return self.height/math.cos(math.radians(self.tilt))

    def radial_step(self):
        return self.step

    @property
    def k(self):
        return (self.bottom-self.top)/(2*self.axial)

    @property
    def angle(self):
        return 2*math.degrees(math.atan(self.k))

    @property
    def slopes(self):
        return -math.tan(math.radians(self.tilt)), math.tan(math.radians(self.opening-self.tilt))

    @property
    def margin(self):
        return max(2., self.thickness)

    @property
    def datum(self):
        m = abs(self.slopes[0])
        return self.margin + m*(self.bottom/2+self.step)/(1-self.k*m) + self.shift

    @property
    def diameter(self):
        """Diameter of the uncut sheet shell, at z=0."""
        return self.bottom + 2*self.k*self.datum

    @property
    def stock(self):
        m = abs(self.slopes[1])
        return self.datum+self.axial+m*(self.top/2+self.step)/(1+self.k*m)+self.margin+self.extra

    @property
    def extent(self):
        return self.diameter/2+2*self.step+5.

    def plane_at(self, upper, u):
        return self.datum + (self.axial if upper else 0.) + self.slopes[upper]*u

    def rim(self, upper, theta):
        slope = self.slopes[upper]*math.cos(theta+math.radians(self.seam))
        return (self.plane_at(upper, 0.)+slope*self.diameter/2)/(1+self.k*slope)

    def boundary(self, upper, fraction):
        """Intersection with the contact strip. Its azimuth changes with z."""
        dx, dy = self.direction
        low, high = 0., self.stock
        for _ in range(50):
            x, y, z = self.contact(fraction, (low+high)/2)
            if z < self.plane_at(upper, dx*x+dy*y):
                low = z
            else:
                high = z
        return self.contact(fraction, (low+high)/2)

    def contour(self, upper=True):
        extent = self.extent
        dx, dy = self.direction
        ends = (self.plane_at(upper, -extent), self.plane_at(upper, extent))
        closing = min(0., *ends)-5. if upper else max(self.stock, *ends)+5.
        return [(u*dx, u*dy, self.plane_at(upper, u) if side == upper else closing)
                for side, u in ((True, -extent), (True, extent), (False, extent), (False, -extent))]

    def face_side(self, point, normal):
        x, y, z = point
        nx, ny, nz = normal
        dx, dy = self.direction
        for side, slope in enumerate(self.slopes):
            if (abs(z-self.plane_at(side, x*dx+y*dy)) <= .001 and
                    math.hypot(nx+nz*slope*dx, ny+nz*slope*dy) < 1e-6):
                return side
        raise ValueError("Грань торца не совпала с секущей плоскостью.")

    def flat(self, upper, theta):
        return _flat_point(self, theta, self.rim(upper, theta))

    def deviation(self, upper, point):
        return math.dist(self.flat(upper, flat_azimuth(self, point)), point)


def _read_rim(lines, shell, seam, upper):
    dx, dy = math.cos(math.radians(seam)), -math.sin(math.radians(seam))
    limit = shell.radius + shell.thickness*math.hypot(1., shell.slope)

    def project(pt):
        x, y, _ = pt
        if abs(y*dx-x*dy) > .001:
            raise ValueError("Контур вышел из плоскости среза.")
        return x*dx+y*dy

    rims = []
    for line in lines:
        a, b = sorted(line, key=project)
        u, v = project(a), project(b)
        if u < -limit and v > limit:
            slope = (b[2]-a[2])/(v-u)
            rims.append((a[2]-slope*u, slope, a, b))
    if len(lines) != 4 or len(rims) != 2:
        raise ValueError("Два торца должны перекрывать всю обечайку.")
    (z0, m0, a, b), (z1, m1, c, d) = sorted(rims)
    if (math.dist(a[:2], c[:2]) > .001 or math.dist(b[:2], d[:2]) > .001
            or a[2] >= c[2] or b[2] >= d[2]):
        raise ValueError("Нарушены границы эскиза торцов.")
    check_contour(lines, [a, b, d, c])
    if upper and max(a[2], b[2]) < 0 < z1 < shell.height:
        return z1, m1
    if not upper and 0 < z0 < shell.height < min(c[2], d[2]):
        return z0, m0
    raise ValueError("Замыкающая сторона выреза должна быть за пределами заготовки.")


def read_planes(lower, upper, shell, seam):
    """Recover E and F from both actual slopes in the oriented axial plane."""
    z0, m0 = _read_rim(lower, shell, seam, False)
    z1, m1 = _read_rim(upper, shell, seam, True)
    if z0 >= z1:
        raise ValueError("Верхний срез должен быть выше нижнего.")
    e = -math.degrees(math.atan(m0))
    f = math.degrees(math.atan(m1))+e
    return dict(D=2*shell.radius_at(z0), d=2*shell.radius_at(z1), H=(z1-z0)*math.cos(math.radians(e)),
                E=0. if abs(e) < 1e-9 else e, F=0. if abs(f) < 1e-9 else f, B=seam)
