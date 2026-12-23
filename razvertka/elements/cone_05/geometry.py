"""Eccentric cone with parallel circular end sections. Lengths in mm, B in degrees."""
from dataclasses import dataclass
import math

from geometry import Parameters


def _integral(fn, a, b, tol=1e-12):
    """Adaptive Simpson integration with a bounded recursion depth."""
    def refine(x, y, l, m, r, eps, depth):
        mid = (x+y)/2
        u, v = fn((x+mid)/2), fn((mid+y)/2)
        coarse = (y-x)*(l+4*m+r)/6
        fine = (y-x)*(l+4*u+2*m+4*v+r)/12
        if abs(fine-coarse) <= 15*eps:
            return fine+(fine-coarse)/15
        if not depth:
            raise ValueError("Не удалось вычислить угол развёртки с заданной точностью.")
        return (refine(x, mid, l, u, m, eps/2, depth-1)
                + refine(mid, y, m, v, r, eps/2, depth-1))

    # Split also at quadrant boundaries to avoid aliasing periodic functions.
    cuts = [a] + [i*math.pi/2 for i in range(math.floor(2*a/math.pi)+1, math.ceil(2*b/math.pi))
                  if a < i*math.pi/2 < b] + [b]
    return math.fsum(refine(x,y,fn(x),fn((x+y)/2),fn(y),tol/(len(cuts)-1),18)
                     for x,y in zip(cuts,cuts[1:]))


@dataclass(frozen=True)
class EccentricCone:
    bottom: float = 300.
    top: float = 120.
    height: float = 300.
    offset: float = 60.
    seam: float = 45.
    thickness: float = 2.
    lap: float = 6.

    def __post_init__(self):
        if any(type(x) not in (float,int) or not math.isfinite(x) for x in vars(self).values()):
            raise ValueError("Параметры должны быть конечными числами.")
        if not 0 < self.top < self.bottom or min(self.height,self.thickness,self.lap) <= 0:
            raise ValueError("Требуются D > d > 0 и положительные H, s и L.")
        if not 0 <= self.seam < 360:
            raise ValueError("Положение шва задайте в пределах 0° ≤ B < 360°.")
        if not math.isfinite(self.step) or self.inner[1] <= 0:
            raise ValueError("Толщина листа слишком велика для малого торца.")
        # The same transition and lead limits apply at zero offset.
        Parameters.for_cone(self.bottom, self.top, self.height, self.thickness, self.lap)

    @property
    def b(self):
        return math.radians(self.seam)

    @property
    def k(self):
        return (self.bottom-self.top)/(2*self.height)

    @property
    def u(self):
        return self.offset/self.height

    @property
    def step(self):
        """Half the loss of diameter in the axial section, Unwrap formulas 28 and 32."""
        return self.thickness*(math.hypot(1., self.k+self.u)+math.hypot(1., self.k-self.u))/2

    @property
    def neutral(self):
        return self.bottom-self.step, self.top-self.step

    def radial_step(self):
        return self.step

    @property
    def inner(self):
        return self.bottom-2*self.step, self.top-2*self.step

    @classmethod
    def from_inner(cls, bottom, top, height, offset, seam, thickness, lap):
        if any(type(x) not in (int,float) or not math.isfinite(x)
               for x in (bottom,top,height,offset,seam,thickness,lap)):
            raise ValueError("Параметры должны быть конечными числами.")
        if not bottom > top > 0 or height <= 0:
            raise ValueError("Для внутренних размеров нужны D > d > 0 и H > 0.")
        k, u = (bottom-top)/(2*height), offset/height
        add = thickness*(math.hypot(1., k+u)+math.hypot(1., k-u))
        return cls(bottom+add, top+add, height, offset, seam, thickness, lap)

    def radius(self, z):
        if not 0 <= z <= self.height:
            raise ValueError("Сечение за пределами патрубка.")
        return self.bottom/2-self.k*z

    def point(self, z, theta):
        r = self.radius(z)
        return self.u*z+r*math.cos(theta), r*math.sin(theta), z

    def generator(self, theta):
        delta = (self.bottom-self.top)/2
        return math.hypot(self.height, self.offset-delta*math.cos(theta), delta*math.sin(theta))

    def contact(self, z, fraction):
        if not 0 <= fraction <= 1:
            raise ValueError("Точка вне полосы нахлёста.")
        return self.point(z, self.b+fraction*self.lap/self.radius(z))

    def _rate(self, theta):
        # For direction g of the generator, |g × g'| / |g|² gives the
        # developed angle rate. Factor out k for very small taper.
        w = math.hypot(1., self.k-self.u*math.cos(theta))
        return w/(self.generator(theta)/self.height)**2

    def _sweep(self, t):
        if not 0 <= t <= math.tau:
            raise ValueError("Угол отсчитывается от начала шва за один оборот.")
        if self.offset == 0:
            return t/math.hypot(1., self.k)
        return _integral(self._rate, self.b, self.b+t)

    def developed_angle(self, t):
        return self.k*self._sweep(t)

    def flat(self, z, t):
        """Reference neutral wall, before the transition and lap.

        t is the azimuth from the seam. Origin at its lower end. The X
        direction follows the first generator towards the smaller opening.
        Use angle differences to avoid subtracting two huge apex radii.
        """
        r = self.radius(z)-self.step/2
        g0 = self.generator(self.b)/self.height
        g = self.generator(self.b+t)/self.height
        phi = self.developed_angle(t)
        diff = 2*self.u*(math.cos(self.b+t)-math.cos(self.b))/(g0+g)
        return (z*g0 + r*(diff+g*2*math.sin(phi/2)**2/self.k),
                r*g*math.sin(phi)/self.k)
