"""Profile for a drafted sheet shell and reference calculations for two-sketch trials."""
from dataclasses import dataclass
import cmath
from math import atan, atan2, comb, cos, degrees, factorial, hypot, isfinite, pi, radians, sin, sqrt
import json

@dataclass(frozen=True)
class Parameters:
    bottom: float = 300.0
    top: float = 80.0
    height: float = 400.0
    thickness: float = 2.0
    lap: float = 6.0
    q: float = 0.35
    lead_degrees: float = 9.0

    def __post_init__(self):
        if not all(isfinite(x) for x in vars(self).values()):
            raise ValueError("Nonfinite geometry parameter")
        if not 0 < self.thickness < self.top / 2 < self.bottom / 2 or not self.height > 0:
            raise ValueError("Invalid diameters, height or thickness")
        if not 0 < self.q <= 0.5 or not 0 < self.lead_degrees < 45:
            raise ValueError("Outside supported transition/lead interval")
        if not 0 < self.lap < self.top / 2 * radians(self.lead_degrees):
            raise ValueError("Lead is too short for required trim at top")
        # The second tangent arc must still have a positive inner radius
        # at the top. The separate two-sketch trial has its own bound.
        if self.top * (1 - cos(atan(self.q))) <= self.radial_step():
            raise ValueError("Недостаточно места для перехода у шва. Увеличьте малый диаметр или уменьшите толщину.")

    @classmethod
    def for_cone(cls, bottom, top, height, thickness, lap, *, inner=False):
        """Normalize end diameters to the outer surface before sizing the lap."""
        if not all(isfinite(x) and x > 0 for x in (bottom, top, height, thickness, lap)):
            raise ValueError("Все размеры должны быть положительными числами.")
        if bottom <= top:
            raise ValueError("Большой диаметр должен быть больше малого.")
        # At fixed z the normal thickness projects to a larger radial step.
        # Offsetting both ends equally leaves the slope unchanged.
        step = thickness * hypot(1, (bottom-top)/(2*height))
        if inner:
            bottom += 2*step
            top += 2*step
        if thickness >= top / 2:
            raise ValueError("Толщина должна быть меньше радиуса малого торца.")
        angle = degrees(2*lap/top)
        if angle >= 45:
            raise ValueError(f"Для этого малого диаметра задайте нахлёст меньше {top*pi/8:.4g} мм.")
        lead = max(9., angle + min(.4, (45-angle)/2))
        q = .35 if top*(1-cos(atan(.35))) > step else .5
        return cls(bottom, top, height, thickness, lap, q, lead)

    @property
    def k(self):
        return (self.bottom - self.top) / (2 * self.height)

    @property
    def s(self):
        return hypot(1, self.k)

    def R(self, z):
        return self.bottom / 2 - self.k * z

    def radial_step(self, clearance=0.0):
        if not isfinite(clearance) or clearance < 0:
            raise ValueError("Clearance must be nonnegative")
        return (self.thickness + clearance) * self.s


def _add(*arr):
    return [sum(a[i] for a in arr if i < len(a)) for i in range(max(map(len, arr)))]


def _scale(a, s):
    return [x * s for x in a]


def _mul(a, *others):
    for b in others:
        out = [0.] * (len(a) + len(b) - 1)
        for i, u in enumerate(a):
            for j, v in enumerate(b):
                out[i + j] += u * v
        a = out
    return a


def _bez(poly, degree):
    return [sum(comb(i, j) * poly[j] / comb(degree, j) for j in range(min(i + 1, len(poly))))
            for i in range(degree + 1)]


def _polar(radius, a):
    return (radius * cos(a), radius * sin(a))


def support(p, u, clearance=0.):
    """Return transition angle, h, h' and h'' (derivatives by normal angle)."""
    q = p.q * (u - 1)
    w = (1 + q * q) / (2 * p.q)
    S = u**3 * (10 - 15 * u + 6 * u * u)
    S1 = 30 * u * u * (u - 1)**2
    S2 = 60 * u * (u - 1) * (2 * u - 1)
    d = p.radial_step(clearance)
    return (2 * atan(q), d * S, d * S1 * w, d * (S2 * w * w + S1 * q * w))


def transition_point(p, z, u, clearance=0.):
    a, h, hp, _ = support(p, u, clearance)
    r = p.R(z) + h
    return r * cos(a) - hp * sin(a), r * sin(a) + hp * cos(a)


def _arc(radius, a0, a1, center=(0., 0.)):
    return {"type": "arc", "center": center, "radius": radius,
            "start_deg": degrees(a0) % 360, "end_deg": degrees(a1) % 360,
            "sweep_deg": degrees(a1-a0),
            "start": tuple(x + y for x, y in zip(_polar(radius, a0), center)),
            "end": tuple(x + y for x, y in zip(_polar(radius, a1), center))}


def shell_profile(p, clearance=0.):
    """One sketch for KOMPAS 'Обечайка'. Draft reduces all radii by k*z.

    Two tangent arcs lift the lip by d. Matching the two points at
    normal angle -t gives 2*h*(1-cos(t)) = d. The centers stay fixed.
    """
    r = p.R(0)
    t = atan(p.q)
    d = p.radial_step(clearance)
    h = d / (2 * (1 - cos(t)))
    if p.R(p.height) + d - h <= p.radial_step():
        raise ValueError("Transition too tight at small end")
    return [
        _arc(r, 0, 2*pi - 2*t),
        _arc(r+h, -2*t, -t, _polar(-h, -2*t)),
        _arc(r+d-h, -t, 0, (h, 0.)),
        _arc(r+d, 0, radians(p.lead_degrees)),
    ]


def flat_lap_curves(p, small_arc_radius):
    """Rational Bezier spans on the inner face of the flattened outer lip.

    The origin is the developed apex. The real axis follows the start of
    the overlap. Use the actual arc radius from CAD to account for K and
    the bevel at the end of the sheet.
    """
    b = p.k / p.s
    length = p.height * p.s
    # Extend the cutter past each end. Isolate the short spans the
    # kernel clips at the rims to limit refitting error when rolling back.
    margin = min(2., length/12, p.top/40)
    # On the opposite face the large rim extends by thickness*tan(draft).
    overrun = max(margin, p.thickness*p.k + margin/2)
    stations = (-margin, 4*margin, length-4*margin, length+overrun)
    for start, end in zip(stations, stations[1:]):
        # Linear polynomials in the local parameter t in [0,1].
        r = [p.R(p.height) + b*start, b*(end-start)]
        rho = [small_arc_radius + start, end-start]
        # The contact angle lap/R becomes b*lap/R in the flat pattern.
        # Center the expansion in angle for wide seams. Clear R^n before
        # converting the polynomial numerator and denominator to Bernstein form.
        angle = b*p.lap
        mid = angle*(1/r[0] + 1/sum(r))/2
        n = 6 if angle/r[0]-mid < .06 else 10
        delta = [angle-mid*r[0], -mid*r[1]]
        powers = [[1.]]
        shifts = [[1.]]
        for _ in range(n):
            powers.append(_mul(powers[-1], r))
            shifts.append(_mul(shifts[-1], delta))
        terms = [_scale(_mul(powers[n-i], shifts[i]), 1j**i / factorial(i)) for i in range(n+1)]
        xy = _bez(_scale(_mul(rho, _add(*terms)), cmath.exp(1j*mid)), n+1)
        w = _bez(powers[n], n+1)
        yield [v/d for v, d in zip(xy, w)], [d/w[-1] for d in w]


def transition_nurbs(p, z, clearance=0.):
    q = [-p.q, p.q]
    qq = _mul(q, q)
    E, F, W = _add([1.], _scale(qq, -1)), _scale(q, 2), _add([1.], qq)
    h = _scale([0, 0, 0, 10, -15, 6], p.radial_step(clearance))
    hp = _scale([0, 0, 30, -60, 30], p.radial_step(clearance) / (2 * p.q))
    d = p.R(z)
    X = _add(_mul(_add([d], h), E), _scale(_mul(hp, W, F), -1))
    Y = _add(_mul(_add([d], h), F), _mul(hp, W, E))
    pw = list(zip(_bez(X, 8), _bez(Y, 8), _bez(W, 8)))
    points = [(x / w, y / w) for x, y, w in pw]
    return {"type": "nurbs", "degree": 8, "start": points[0], "end": points[-1],
            "points": points, "weights": [w for x, y, w in pw],
            "knots": [0.] * 9 + [1.] * 9}


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def transition_arcs(p, z, clearance=0., pairs=12):
    """G1 biarcs. Equal-angle matching gives true conical ruled strips."""
    if not 3 <= pairs <= 64:
        raise ValueError("Use 3..64 biarc pairs")
    out = []
    for i in range(pairs):
        u0, u1 = i / pairs, (i + 1) / pairs
        a0, a1 = support(p, u0, clearance)[0], support(p, u1, clearance)[0]
        am = (a0 + a1) / 2
        n0, nm, n1 = _polar(1., a0), _polar(1., am), _polar(1., a1)
        p0, p1 = transition_point(p, z, u0, clearance), transition_point(p, z, u1, clearance)
        v, w, b = (tuple(x - y for x, y in zip(a, q)) for a, q in [(nm,n0), (n1,nm), (p1,p0)])
        det = _cross(v, w)
        r, s = _cross(b, w) / det, _cross(v, b) / det
        if min(r, s) <= p.radial_step():
            raise ValueError("Biarc approximation led to local inversion after thickness offset")
        c0 = tuple(x - r * y for x, y in zip(p0, n0))
        pm = tuple(x + r * y for x, y in zip(c0, nm))
        c1 = tuple(x - s * y for x, y in zip(pm, nm))
        out += [_arc(r, a0, am, c0), _arc(s, am, a1, c1)]
    return out


def build_profiles(p=None, mode="exact-pretrim", clearance=0., approximation="nurbs", pairs=12):
    """Return dict with sections {z, segments}. Sketch is the *outer* boundary; set 2mm inward.
    Each arc has start_deg=end angle Y-positive convention, sweep_deg always positive.
    NURBS knots given explicitly; weights are mandatory.
    """
    p = p if p is not None else Parameters()
    d = p.radial_step(clearance)
    if mode not in ("exact-pretrim", "skew-trial"):
        raise ValueError("Unknown experiment mode")
    if approximation not in ("nurbs", "biarcs"):
        raise ValueError("Unknown transition approximation")
    # Sufficient convexity bound for the smooth two-sketch trial.
    W = (1 + p.q**2) / (2 * p.q)
    if p.top/2 - p.radial_step() - d*((10/sqrt(3))*W**2 + 1.875*p.q*W) <= 0:
        raise ValueError("Transition inner profile may become singular")
    sections = []
    a0 = 2*pi - 2*atan(p.q)
    for z in (0., p.height):
        r = p.R(z)
        parts = [_arc(r, 0., 2*pi/3), _arc(r, 2*pi/3, 4*pi/3), _arc(r, 4*pi/3, a0)]
        parts += [transition_nurbs(p, z, clearance)] if approximation == "nurbs" else transition_arcs(p, z, clearance, pairs)
        lead = radians(p.lead_degrees) if mode == "exact-pretrim" else p.lap/r
        parts += [_arc(r+d, 0., lead)]
        sections.append({"z": z, "segments": parts})
    return {"parameters": vars(p), "mode": mode, "approximation": approximation,
            "clearance_mm": clearance, "sections": sections}


def analytic_trim(p, z, layer_fraction=0., clearance=0.):
    """Desired trim point; datum layer=0 is common interface, 1 is wall exterior.
    Formula describes a UV trim, not a straight loft edge or CAD operation.
    """
    if not 0. <= z <= p.height or not 0. <= layer_fraction <= 1.:
        raise ValueError("Out of domain")
    r = p.R(z)
    radius = r + (clearance + layer_fraction * p.thickness) * p.s
    return (*_polar(radius, p.lap/r), z)


def trial_landing(p, z, u, mode, clearance=0.):
    """Linear interpolation in matched normalized angle. Returns projected seam width
    and signed normal clearance of true-normal inner offset vs nominal outer cone."""
    if mode not in ("exact-pretrim", "skew-trial"):
        raise ValueError("Unknown experiment mode")
    v=z/p.height
    R0,R1=p.bottom/2,p.top/2
    A,B=(radians(p.lead_degrees),)*2 if mode=="exact-pretrim" else (p.lap/R0,p.lap/R1)
    r0,r1=R0+p.radial_step(clearance),R1+p.radial_step(clearance)
    ca,cb,sa,sb=cos(A*u),cos(B*u),sin(A*u),sin(B*u)
    x,y=(1-v)*r0*ca + v*r1*cb,(1-v)*r0*sa + v*r1*sb
    dx,dy=-(1-v)*r0*A*sa-v*r1*B*sb,(1-v)*r0*A*ca+v*r1*B*cb
    vx,vy=(r1*cb-r0*ca)/p.height,(r1*sb-r0*sa)/p.height
    Nx,Ny,Nz=dy,-dx,dx*vy-dy*vx
    n=sqrt(Nx*Nx+Ny*Ny+Nz*Nz)
    inner=(x-p.thickness*Nx/n,y-p.thickness*Ny/n,z-p.thickness*Nz/n)
    g=(hypot(inner[0],inner[1])-p.R(inner[2]))/p.s
    return p.R(z)*atan2(y,x), g


def audit(p=None, mode="exact-pretrim", clearance=0., samples=2000):
    p=p if p is not None else Parameters()
    zw=[(i*p.height/samples,trial_landing(p,i*p.height/samples,1.,mode,clearance)[0]) for i in range(samples+1)]
    zgg=[(i*p.height/samples,j/10,trial_landing(p,i*p.height/samples,j/10,mode,clearance)[1]) for i in range(samples+1) for j in range(11)]
    return {"projected_width_mm_bottom_top": [zw[0][1],zw[-1][1]],
            "width_min_at_z_mm": min(zw,key=lambda x:x[1]),
            "width_max_at_z_mm": max(zw,key=lambda x:x[1]),
            "signed_normal_gap_min_at_z_u_mm": min(zgg,key=lambda x:x[2])}

if __name__ == "__main__":
    import argparse
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--mode",choices=("exact-pretrim","skew-trial"),default="exact-pretrim")
    a.add_argument("--approximation",choices=("nurbs","biarcs"),default="nurbs")
    a.add_argument("--clearance",type=float,default=0.)
    opt=a.parse_args()
    print(json.dumps(build_profiles(mode=opt.mode,approximation=opt.approximation,clearance=opt.clearance)
                      | {"audit":audit(mode=opt.mode,clearance=opt.clearance)},indent=2))

def biarc_flat_trim(p=None, clearance=0., pairs=12, stations=400):
    """Expected neutral-plane trimming curve for *biarc*, matched-angle mode.
    Returns points to compare with / register on a genuinely flattened native body.
    This both validates native unfolding and provides a calculable nominal cut line;
    executing a modeled trim and re-bend needs a real KOMPAS session.
    """
    p=p if p is not None else Parameters()
    if not 2 <= stations <= 10000:
        raise ValueError("At least two and at most 10000 tracing intervals required")
    segments=build_profiles(p,clearance=clearance,approximation="biarcs",pairs=pairs)["sections"][0]["segments"]
    b=p.k/p.s
    radius_offset=p.radial_step()/2
    cx=cy=0.
    phi=-pi*b
    for i,seg in enumerate(segments):
        if i:
            amount=(segments[i-1]["radius"]-seg["radius"])/b
            cx+=amount*cos(phi)
            cy+=amount*sin(phi)
        if i < len(segments)-1:
            phi+=b*radians(seg["sweep_deg"])
    z=[p.height*i/stations for i in range(stations+1)]
    d0=segments[-1]["radius"]-p.bottom/2
    def flat_at(zz, angle):
        arm=(p.R(zz)+d0-radius_offset)/b
        x,y=_polar(arm,phi+b*angle)
        return (cx+x,cy+y)
    return {"landing_center_mm":(cx,cy), "landing_start_angle_radian":phi,
            "z_mm":z,
            "trim_xy_mm":[flat_at(zz,p.lap/p.R(zz)) for zz in z],
            "pretrim_xy_mm":[flat_at(zz,radians(p.lead_degrees)) for zz in z]}
