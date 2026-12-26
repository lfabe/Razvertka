"""Verify the two real edges on the common bevel of the conical fork."""
from dataclasses import replace
import math

from ruled_lap_v24 import coords,model_objects
from razvertka.composite.model import KitError
from ..cylinder_01.reader import TOL
from ..tee_03.model import Rim
from .adapter import Leg,Tee4


def require(condition,message,role):
    if not condition:
        raise KitError('UNVERIFIED_JOINT',message,role)


def check_positions(layout,actual):
    return fork_positions(Tee4(),layout,actual)


def fork_positions(element,layout,actual):
    ref = element.prepare(dict(layout.inputs))
    require(layout.key==element.key and actual.keys()==element.seams.keys() and len(layout.members)==2 and
            layout.joints==ref.joints,'Проверьте состав и стык тройника.','root')
    params = {}
    for m,target in zip(layout.members,ref.members):
        r = m.role
        require((r,m.key,m.inputs)==(target.role,target.key,target.inputs),
                'Проверьте тип и размеры звена.',r)
        p = Leg().prepare(dict(m.inputs)).geometry
        # Only the apex-side stock allowance may translate the local origin.
        delta = tuple(x-y for x,y in zip(target.pose.origin,m.pose.origin))
        shift = math.sumprod(delta,target.pose.z)
        pose = replace(target.pose,origin=target.pose.point((0.,0.,-shift)))
        require(p.datum+shift>TOL and not element.moved(m.pose,pose,layout)
                and not element.moved(actual[r].pose,pose,layout),
                'Нарушено положение конического звена.',r)
        params[r] = replace(p,shift=shift)
    return params


def joint_points(p,inner):
    """Travel from one crease to the other along the mating half only."""
    radius = p.bottom/2-(p.step if inner else 0.)
    half = math.acos(p.offset/radius)
    m = p.slopes[1]
    for index in range(65):
        phi = half*(index/32-1.)
        w = m*(radius*math.cos(phi)-p.offset)/(1+p.k*m*math.cos(phi))
        rho = radius-p.k*w
        theta = phi-math.radians(p.seam)
        yield rho*math.cos(theta),rho*math.sin(theta),w+p.datum


def verify_piece(api,part,p,role):
    q = api.query
    faces = model_objects(api,q(part,'IFeature7'),6,'IFace')
    require(faces,'Нет граней конического звена.',role)
    body = q(faces[0].Body,'IBody7')
    require(body.IsSolid,'Нет твёрдого тела звена.',role)
    caps,lower,match,walls,other = [],[],[],[],[]
    dx,dy = p.direction
    for f in faces:
        require(q(f.Body,'IBody7').Reference==body.Reference,'Лишнее тело звена.',role)
        owner = q(q(f,'IModelObject').Owner,'IModelObject')
        if f.IsPlanar and owner.ModelObjectType==26:
            normal = coords(f.GetNormal(.5,.5))
            try:
                upper = p.face_side(coords(f.GetPoint(.5,.5)),normal)
            except ValueError:
                other.append(f)
            else:
                if upper and normal[2]>0:
                    caps.append(f)
                elif not upper and normal[2]<0:
                    (match if normal[0]*dx+normal[1]*dy>1e-8 else lower).append(f)
                else:
                    other.append(f)
        elif owner.ModelObjectType==545 and f.IsCone:
            walls.append(f)
        elif owner.ModelObjectType not in (545,78):
            other.append(f)
    require(len(caps)==4 and len(lower)==5 and len(match)==1 and len(walls)==8,
            'Не подтверждены свободный торец и оба скоса.',role)
    require(not any(f.IsConnectedWith(c) for c in caps+lower+match for f in other),
            'Сторонняя операция изменила торец тройника.',role)
    rim = Rim(api,match)
    deviation = max(rim.distance(pt) for side in (True,False) for pt in joint_points(p,side))
    require(deviation<=TOL,f'Ошибка кромки стыка {deviation:.6g} мм.',role)
    # The two halves of the lower rim must share both crease edges.
    require(sum(f.IsConnectedWith(match[0]) for f in lower)==2,
            'Оборвана линия сопряжения у основания.',role)
    return deviation


def verify_assembly(api,parts,layout,actual):
    params = check_positions(layout,actual)
    errors = {r:verify_piece(api,parts[r],p,r) for r,p in params.items()}
    for inner in (False,True):
        left,right = [[actual[r].pose.point(pt) for pt in joint_points(params[r],inner)]
                      for r in ('left','right')]
        require(max(map(math.dist,left,reversed(right)))<=TOL,
                'Кромки звеньев не совпали в сборке.','root')
    return errors
