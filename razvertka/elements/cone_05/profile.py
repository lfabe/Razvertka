"""Matched arc sections of the untrimmed loft. Angles in radians."""
from dataclasses import dataclass
import math

from geometry import Parameters, _arc


@dataclass(frozen=True)
class Lip:
    start: float
    end: float
    center: complex
    rise: float
    error: float


def _unit(theta):
    return complex(math.cos(theta), math.sin(theta))


def lip_circle(p, *, native=False):
    """Enclose the required normal offset by one circular arc.

    At angle t, the moving section needs an additional support distance
    h = s sqrt(1 + (k-u cos t)^2). A circle has support d + C dot n.
    Match h and two derivatives at the middle, then bound the remainder
    by solving e'' + e = (h'' + h)(middle) - (h'' + h)(t).
    """
    stock = Parameters.for_cone(p.bottom, p.top, p.height, p.thickness, p.lap)
    start = p.b - (math.radians(.2) if p.offset or native else 0.)
    end = p.b + math.radians(stock.lead_degrees)
    mid, half = (start+end)/2, (end-start)/2
    u, s = p.u, p.thickness
    m = p.k-u*math.cos(mid)
    w = math.hypot(1., m)
    first = s*m*u*math.sin(mid)/w
    second = s*((u*math.sin(mid))**2/w**3 + m*u*math.cos(mid)/w)
    center = complex(-second, first)*_unit(mid)
    # |(h+h'')'| <= 3s u² (1/2 + .287 |u|), since
    # max |m|/(1+m²)^(5/2) < .287 and |sin t cos t| <= 1/2.
    bound = 3*s*u*u*(.5+.287*abs(u))
    error = bound*half**3/6
    # Move the supporting circle outwards by the error bound so that
    # the fitted lip cannot enter the outer wall. Budget half the tolerance.
    if 2*error > .0005:
        raise ValueError("Не подтверждён контакт кромок. Уменьшите смещение X или увеличьте H.")
    if u and bound*half**2/2 >= p.top/2*math.sin(math.radians(.2)):
        raise ValueError("Недостаточно запаса для подрезки нахлёста.")
    return Lip(start, end, center, s*w+second+error, 2*error)


def profiles(p, *, native=False):
    """Two tangent transitions share endpoints with the main and lip arcs.

    Moving each centre by X and reducing every radius by (D-d)/2
    preserves the tangent plane along each corresponding generator.
    """
    lip = lip_circle(p,native=native)
    # For each arc the inner offset at fixed z must retain positive
    # curvature radius. h+h'' = s |g|²/w³ for a unit-height generator g.
    minimum = p.thickness*(1+(p.k+abs(p.u))**2)
    for q in (.35, .5):
        t = math.atan(q)
        a, b, c = lip.start-2*t, lip.start-t, lip.start
        n0, n1, n2 = map(_unit, (a,b,c))
        v, w = n1-n0, n2-n1
        target = lip.center+lip.rise*n2
        det = (v.conjugate()*w).imag
        dr1 = (target.conjugate()*w).imag/det
        dr2 = (v.conjugate()*target).imag/det
        if p.top/2+min(0.,dr1,dr2,lip.rise) > minimum:
            break
    else:
        raise ValueError("Недостаточно места для переходных дуг на малом торце.")

    def wire(center, radius):
        def arc(d, lo, hi, shift):
            z = center+shift
            return _arc(radius+d, lo, hi, (z.real,z.imag))
        return [arc(0., p.b, a+math.tau, 0j),
                arc(dr1, a, b, -dr1*n0),
                arc(dr2, b, c, -dr1*n0+(dr1-dr2)*n1),
                arc(lip.rise, c, lip.end, lip.center)]

    return wire(0j,p.bottom/2), wire(complex(p.offset),p.top/2)


def landing(p, lip, z):
    """Return lip azimuth and OUTER height for the inner edge at z.

    The normal has a vertical component. Cutting both skins at the same
    profile height would misplace the end of the overlap.
    """
    r = p.radius(z)
    target = _unit(p.b+p.lap/r)
    if p.offset == 0:
        return p.b+p.lap/r, z+p.thickness*p.k/math.hypot(1., p.k)

    def inner(t):
        n = _unit(t)
        m = p.k-p.u*n.real
        shift = p.thickness/math.hypot(1., m)
        dz = m*shift
        point = lip.center+p.u*dz+(r+lip.rise-p.k*dz-shift)*n
        return target.conjugate()*point, z+dz

    a, b = lip.start, lip.end
    if not inner(a)[0].imag < 0 < inner(b)[0].imag:
        raise ValueError("Не хватает длины выступа для заданного нахлёста.")
    for _ in range(50):
        t = (a+b)/2
        if inner(t)[0].imag < 0:
            a = t
        else:
            b = t
    point, height = inner(t)
    if not -1e-9 <= point.real-r <= .001 or abs(point.imag) > .000001:
        raise ValueError("Не подтверждён контакт подрезанной кромки.")
    return t, height


@dataclass(frozen=True)
class SectionArc:
    center: tuple
    radius: float
    length: float
    ends: tuple


def _main_arc(wire):
    main = [a for a in wire if a.length > math.pi*a.radius]
    if len(wire) not in (4, 5) or len(main) != 1:
        raise ValueError("Не определены основная дуга и дуги нахлёста.")
    arc = main[0]
    others = [pt for item in wire if item is not arc for pt in item.ends]
    free = [p for p in arc.ends if all(math.dist(p,q) > .001 for q in others)]
    if len(free) != 1:
        raise ValueError("Не удалось определить начало шва.")
    remaining = [a for a in wire if a is not arc]
    point, = (pt for pt in arc.ends if pt != free[0])
    while remaining:
        matches = [(item, item.ends[1-i]) for item in remaining
                   for i,end in enumerate(item.ends) if math.dist(point,end) <= .001]
        if len(matches) != 1:
            raise ValueError("Нарушено соединение дуг перехода у шва.")
        item, point = matches[0]
        remaining.remove(item)
    x, y, _ = free[0]
    return arc, math.atan2(y-arc.center[1], x-arc.center[0])


def read_sections(lower, upper):
    """Read the two circular rims, independent of API7 edge order and direction."""
    lo, a = _main_arc(lower)
    hi, b = _main_arc(upper)
    x,y,h = hi.center
    if math.hypot(*lo.center) > .001 or abs(y) > .001 or h <= 0:
        raise ValueError("Проверьте опорные плоскости и смещение вдоль X.")
    if not lo.radius > hi.radius > 0:
        raise ValueError("Диаметр основания должен превышать диаметр верха.")
    if abs(math.remainder(a-b,math.tau))*lo.radius > .001:
        raise ValueError("Начала шва на двух профилях не совпадают по углу.")
    seam = math.degrees(a) % 360.
    return dict(D=2*lo.radius, d=2*hi.radius, H=h, X=x, B=0. if 360.-seam < 1e-9 else seam)
