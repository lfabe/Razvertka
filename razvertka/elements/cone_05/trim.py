"""Native ID 215 allowance and developed cut on the last panel."""
import math

from geometry import _arc
from razvertka.kompas_v24.tree import ECCENTRIC_SEGMENTS as COUNT
from .development import _advance, _point
from .profile import profiles, lip_circle, landing


SPLIT_FRACTION = .9


def angles(p):
    lip = lip_circle(p, native=True)
    start = p.b+2*SPLIT_FRACTION*p.lap/p.bottom
    end = min(p.b+2.1*p.lap/p.top, lip.end)
    if end-start > .11 or start-lip.start > .09:
        raise ValueError("Слишком длинный выступ для точного контакта. Увеличьте диаметры или уменьшите L.")
    return start, end


def native_profiles(p):
    # v24 approximates the offset surface separately for each circular arc.
    # Split before the shortest overlap angle, keeping the cut on one face.
    start, end = angles(p)
    wires = profiles(p, native=True)
    for wire in wires:
        lip = wire.pop()
        a = math.radians(lip["start_deg"])
        a = start - (start-a) % math.tau
        wire.extend(_arc(lip["radius"], x, y, lip["center"])
                    for x, y in ((a, start), (start, end)))
    return wires


def cut_path(p, corrections=None):
    """Local X along the first ruling of the last outer panel."""
    lip = lip_circle(p, native=True)
    start, end = angles(p)
    # Equal radius ratios distribute the interpolation error in angular
    # coordinates. The API7 rebend interpolates each segment separately.
    ratio = math.log(p.top/p.bottom)
    interpolation = p.lap*math.sinh(ratio/(2*COUNT))**2
    if interpolation > .00145:
        raise ValueError("Слишком велика разница диаметров для точной подрезки нахлёста.")
    # Initial estimate of the rebend bias, calibrated on the v24 specimen.
    # The actual edge is measured after rebending, including span interiors.
    bias = min(.00078, interpolation*1.43)
    points = []
    heights = []
    for i in range(COUNT+1):
        z = p.height*math.expm1(ratio*i/COUNT)/math.expm1(ratio) if i < COUNT else p.height
        t, h = landing(p, lip, z)
        heights.append((z, h))
        if not start < t < end:
            raise ValueError("Подрезка выходит за пределы площадки нахлёста.")
        frame = _advance(p, p.bottom/2+lip.rise, (0j, 0.), start, t, math.radians(.25))
        delta = corrections[i] if corrections else 0.
        points.append(_point(p, frame, t, h)-1j*(bias+delta))
    # The inner contact and corresponding point on the outer lip can
    # straddle the end plane. Extend the cut through both skins even for
    # short cones and outward-leaning generators (negative axial shift).
    for i, j, margin, sign in ((0, 1, .18, 1), (-1, -2, .25, -1)):
        z, h = heights[i]
        step = sign*(heights[j][1]-h)
        if step <= 0:
            raise ValueError("Нарушен порядок точек подрезки.")
        factor = max(margin, (sign*(h-z)+.25)/step)
        points[i] += (points[i]-points[j])*factor
    return points
