"""Check each conical cut in its own component, then compare the mated rims."""
import math

from ..cylinder_01.reader import TOL
from ..tee_04.joint import fork_positions,require,verify_piece
from .adapter import Tee5
from .geometry import section


def check_positions(layout,actual):
    return fork_positions(Tee5(),layout,actual)


def _trace(p,pose,side,inner):
    e = math.pi/2-math.atan(p.slopes[1])
    r = p.bottom/2-(p.step if inner else 0.)
    curve = section(r,p.offset,e,p.k)
    dx,dy = p.direction
    for i in range(129):
        phi = math.pi*i/128
        distance = curve.distance(math.sin(phi))
        t,v = distance*math.sin(phi),side*distance*math.cos(phi)
        u,w = p.offset+t*math.sin(e),p.datum+t*math.cos(e)
        yield pose.point((u*dx-v*dy,u*dy+v*dx,w))


def profiles(params,actual):
    def pair(inner):
        central = _trace(params['central'],actual['central'].pose,-1.,inner)
        inclined = _trace(params['inclined'],actual['inclined'].pose,1.,inner)
        return list(zip(central,inclined,strict=True))
    return pair(False),pair(True)


def verify_assembly(view,parts,layout,actual):
    params = check_positions(layout,actual)
    errors = {r:verify_piece(view,parts[r],p,r) for r,p in params.items()}
    outer,inner = profiles(params,actual)
    joint, = layout.joints
    for outside,inside in zip(outer,inner):
        require(math.dist(*outside)<=TOL,'Не совпадают наружные кромки тройника.','root')
        require(all(abs(math.sumprod(joint.normal,pt)-math.sumprod(joint.normal,joint.center))<=TOL
                    and pt[2]>=-TOL for pt in (*outside,*inside)),
                'Кромка вышла за секущую плоскость.','root')
        require(min(math.dist(pt,joint.center) for pt in outside)>
                max(math.dist(pt,joint.center) for pt in inside)+TOL,
                'Вдоль среза нет общей полосы контакта.','root')
    return errors
