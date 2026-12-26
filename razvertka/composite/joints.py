"""Sheet joints. Linear distances are in mm and poses in assembly space."""
from dataclasses import dataclass
import math

from razvertka.catalog import application_catalog
from .model import HalfJoint, KitError


TOL = .001


def classify(step_mm: float, penetration: bool, plane_error_mm: float) -> str:
    if (any(type(v) not in (float, int) or not math.isfinite(v)
            for v in (step_mm, plane_error_mm)) or step_mm < 0 or type(penetration) is not bool):
        raise KitError('UNVERIFIED_JOINT', 'Не подтверждены измерения стыка.')
    if penetration:
        raise KitError('PENETRATION', 'Обнаружено проникновение материала на стыке.')
    if abs(plane_error_mm) > TOL:
        raise KitError('PLANE_ERROR', f'Ошибка плоскости стыка {plane_error_mm:.6f} мм.')
    return 'STEP' if step_mm > TOL else 'OK'


@dataclass(frozen=True)
class Step:
    role: str
    start: float
    end: float
    height: float


def _rim(member, normal, inner, across=(0.,0.,1.)):
    # Compress the ellipse along the tangent. The transverse axis is
    # shared by both cross sections and lies in the cutting plane.
    pose = member.pose
    x,y,z = across
    u,v,w = normal
    tangent = (y*w-z*v,z*u-x*w,x*v-y*u)
    cosine = abs(math.sumprod(normal, pose.z))
    if (not 0 < cosine <= 1.+1e-9 or abs(math.hypot(*across)-1.)>1e-9
            or abs(math.sumprod(normal,across))>1e-9 or abs(math.sumprod(pose.z,across))>1e-9):
        raise KitError('UNVERIFIED_JOINT', 'Не определён базис торца.', member.role)

    def project(axis):
        return (math.sumprod(axis, tangent) * cosine
                - math.sumprod(axis, normal) * math.sumprod(pose.z, tangent)
                * math.copysign(1., math.sumprod(normal, pose.z)), math.sumprod(axis,across))
    x, y = project(pose.x), project(pose.y)

    def xy(point):
        a, b = point
        return (x[0]*a+y[0]*b, x[1]*a+y[1]*b)

    def angle(point):
        a, b = xy(point)
        return math.atan2(b, a) % math.tau

    p = application_catalog().get(member.key).prepare(dict(member.inputs)).geometry
    sign = 1 if x[0]*y[1] > x[1]*y[0] else -1
    arcs = []
    profile = p.profile()
    for arc in (profile if inner else reversed(profile)):
        radius = arc['radius'] - (p.thickness if inner else 0.)
        # Offset about each arc's own centre, including the two transitions.
        start, end = (angle(tuple(c+(v-c)*radius/arc['radius']
                                  for v, c in zip(arc[key], arc['center'])))
                      for key in ('start', 'end'))
        if sign < 0:
            start, end = end, start
        arcs.append((start, end, xy(arc['center']), radius))
    return arcs


def _boundary(arcs, mid):
    # The base wins on the inside and the lip wins on the outside.
    # Select on the open interval, then take one-sided limits at its ends.
    for start, end, center, radius in arcs:
        if (mid-start) % math.tau < (end-start) % math.tau:
            def radial(theta):
                cx, cy = center
                a = cx*math.cos(theta)+cy*math.sin(theta)
                b = cx*math.sin(theta)-cy*math.cos(theta)
                return a+math.sqrt(radius**2-b**2)
            return radial
    raise KitError('UNVERIFIED_JOINT', 'Разрыв профиля торца.')


def _linear_steps(first, second, normal, inner):
    """Jogged lips on the common flat wall, measured along assembly Z."""
    a,b = sorted((first,second),key=lambda m:m.inputs['P'])
    left,right = a.inputs['P'],b.inputs['P']
    gap = right-left
    if gap <= 1e-8:
        return ()
    s = a.inputs['s']
    width = 0. if inner else a.inputs['L']
    scale = 1./abs(math.sumprod(a.pose.z,normal))
    # The two ramp arcs have radii 2s and 3s (3s and 2s on the inside).
    # When both ramps rise, the largest difference occurs at equal
    # tangent angles. The two centres are 3s-gap apart along Z.
    g = min(3.,gap/s)
    peak = s*g*(6.-g)/(math.sqrt(25.-(3.-g)**2)+4.)
    leading,trailing = (b,a) if inner else (a,b)
    return (Step(leading.role,left-3*s,min(left+width,right),peak*scale),
            Step(trailing.role,max(left+width,right-3*s),right+width,s*scale))


def seam_steps(layout, joint, *, inner=False):
    """Mismatch of verified profiles. Locations in degrees or mm along Z."""
    members = {m.role: m for m in layout.members}
    roles = (joint.first, joint.second)
    if 'P' in members[joint.first].inputs:
        return _linear_steps(members[joint.first],members[joint.second],joint.normal,inner)
    if isinstance(joint,HalfJoint):
        if not 0<=joint.start<=180:
            raise KitError('UNVERIFIED_JOINT','Не подтверждена рабочая половина стыка.')
        begin_cut = math.radians(joint.start)
        end_cut = begin_cut+math.pi
        across = joint.across
    else:
        begin_cut,end_cut,across = 0.,math.tau,(0.,0.,1.)
    rims = [_rim(members[r],joint.normal,inner,across) for r in roles]
    cuts = sorted({begin_cut, end_cut, *(t for arcs in rims for a in arcs for t in a[:2])})
    steps = []
    for lo, hi in zip(cuts, cuts[1:]):
        if hi-lo < 1e-12 or lo<begin_cut or hi>end_cut:
            continue
        a, b = (_boundary(arcs, (lo+hi)/2) for arcs in rims)
        # On the two circular transitions the radius rises monotonically.
        # Opposite windings may exchange the projecting side once.
        def delta(t):
            return b(t)-a(t) if inner else a(t)-b(t)
        bounds = [lo, hi]
        if delta(lo)*delta(hi) < 0:
            left, right = lo, hi
            for _ in range(48):
                mid = (left+right)/2
                if delta(left)*delta(mid) <= 0:
                    right = mid
                else:
                    left = mid
            bounds.insert(1, right)
        for start, end in zip(bounds, bounds[1:]):
            # The derivative of a circle's radial coordinate is monotone
            # on each transition. Include an interior extremum of the difference.
            l, r = start, end
            for _ in range(48):
                u, v = (2*l+r)/3, (l+2*r)/3
                if abs(delta(u)) < abs(delta(v)):
                    l = u
                else:
                    r = v
            peak = max((delta(start), delta(end), delta((l+r)/2)), key=abs)
            if classify(abs(peak), False, 0.) == 'STEP':
                role = roles[int(peak < 0)]
                begin, height = math.degrees(start), abs(peak)
                if steps and steps[-1].role == role and abs(steps[-1].end-begin) < 1e-9:
                    previous = steps.pop()
                    begin, height = previous.start, max(previous.height, height)
                steps.append(Step(role, begin, math.degrees(end), height))
    return tuple(steps)
