"""ID 211 feasibility study. No registration, document writes or COM on import.

The nominal vertex is the point on the inside skin. Z starts at the
outside base rim. The four-arc profile is used ONLY below the seam stop.
"""
from dataclasses import dataclass, fields
import cmath
import math

from geometry import Parameters


@dataclass(frozen=True)
class ApexStudy:
    angle: float = 60.      # Included angle, degrees
    height: float = 400.    # Along the axis, between like rims
    thickness: float = 2.
    lap: float = 6.
    stop_diameter: float = 30.  # Outside diameter where overlap vanishes
    runout: float = 24.         # Axial length, NOT developed length

    def __post_init__(self):
        for f in fields(self):
            x = getattr(self, f.name)
            if type(x) not in (int, float) or not math.isfinite(x) or x <= 0:
                raise ValueError(f"Ожидается положительное число в поле {f.name}.")
        if self.angle >= 180 or not 0 < self.half < math.pi/2:
            raise ValueError("Требуется полный угол от 0° до 180° без границ.")
        if not self.minimum < self.stop_diameter < self.base:
            raise ValueError("Сечение окончания шва вне диапазона обечайки.")
        if not 0 < self.runout < self.stop < self.apex_z:
            raise ValueError("Нет места для окончания нахлёста и вершины.")
        # Also apply the checks used by the actual ruled shell.
        self.shell

    @property
    def half(self):
        return math.radians(self.angle/2)

    @property
    def tip(self):
        return 2*self.thickness*math.cos(self.half)

    @property
    def base(self):
        return 2*self.height*math.tan(self.half)+self.tip

    @property
    def tip_neutral_radius(self):
        # Radius of the inner arc in the reference development, K = 0.5.
        return self.tip/(4*math.sin(self.half))

    @property
    def apex_z(self):
        return self.height-self.thickness*math.sin(self.half)

    @property
    def minimum(self):
        # q <= .5 for the two tangent arcs; lead < 45 degrees.
        step = self.thickness/math.cos(self.half)
        return max(step/(1-math.cos(math.atan(.5))), 8*self.lap/math.pi)

    @property
    def stop(self):
        return (self.base-self.stop_diameter)/(2*math.tan(self.half))

    @property
    def shell(self):
        return Parameters.for_cone(self.base, self.stop_diameter, self.stop, self.thickness, self.lap)

    def width(self, z):
        u = min(1., max(0., (self.stop-z)/self.runout))
        return self.lap*u*u*(3-2*u)


def taper_curves(study, small_arc_radius):
    """Three rational Bezier spans in the plane of the unbent contact face.

    Let x be developed distance from the small rim, b = sin(A/2).
    The polar angle of the cut is b*width(x)/(r0+b*x). Keep the
    zero-width point INSIDE the first span, clear the denominator
    in the Taylor polynomial and convert to Bernstein form as in cone.02.
    """
    from geometry import _add, _bez, _mul, _scale

    p = study.shell
    b = p.k/p.s
    length, ramp = p.height*p.s, study.runout*p.s
    margin = min(2., (length-ramp)/12, ramp/12, p.top/40)
    if not math.isfinite(small_arc_radius) or small_arc_radius <= margin:
        raise ValueError("Нужен фактический радиус дуги разогнутой площадки.")
    overrun = max(margin, p.thickness*p.k+margin/2)
    stations = (-margin, ramp, length-4*margin, length+overrun)
    for start, end in zip(stations, stations[1:]):
        r = [p.top/2+b*start, b*(end-start)]
        rho = [small_arc_radius+start, end-start]
        if start < 0:
            u = [start/ramp, (end-start)/ramp]
            angle = _scale(_mul(u, u, _add([3.], _scale(u, -2))), p.lap*b)
            mid = .5*p.lap*b/r[0]
            n = 6
        else:
            angle = [p.lap*b]
            mid = angle[0]*(1/r[0]+1/sum(r))/2
            n = 8
        # Bound the point error from truncating exp(i*angle) on this span.
        bound = mid if start < 0 else angle[0]/r[0]-mid
        if sum(rho)*bound**(n+1)/math.factorial(n+1) > .00001:
            raise ValueError("Для этого опыта превышен допуск аппроксимации кромки.")
        delta = _add(angle, _scale(r, -mid))
        powers, shifts = [[1.]], [[1.]]
        for _ in range(n):
            powers.append(_mul(powers[-1], r))
            shifts.append(_mul(shifts[-1], delta))
        terms = [_scale(_mul(powers[n-i], shifts[i]), 1j**i/math.factorial(i))
                 for i in range(n+1)]
        num = _scale(_mul(rho, _add(*terms)), cmath.exp(1j*mid))
        xy = _bez(num, len(num)-1)
        w = _bez(powers[n], len(num)-1)
        yield [v/d for v, d in zip(xy, w)], [d/w[-1] for d in w]


def assess_flat(unfolded, valid, levels, thickness):
    """Necessary check only. A successful Unfold flag alone can be misleading."""
    if not unfolded or not valid or not levels or not all(map(math.isfinite, levels)):
        return False
    lo, hi = min(levels), max(levels)
    return abs(hi-lo-thickness) <= .001 and all(min(x-lo, hi-x) <= .001 for x in levels)
