"""Three sheet members of type 204 meet at a common point in the XY plane."""
from math import cos, hypot, radians, sin

from razvertka.composite.model import HalfJoint, KitError, Layout, Member, Pose
from ..cylinder_01.adapter import _number
from ..cylinder_04.adapter import RidgeCylinder


TITLES = {'leg1':'Патрубок 1','leg2':'Патрубок 2','leg3':'Патрубок 3'}
SEAMS = {'leg1':'B1','leg2':'B2','leg3':'B3'}
FIELDS = ('D','s','L','L1','L2','L3','A',*SEAMS.values())


def parameters(inputs, fields):
    if type(inputs) is not dict or set(inputs) != {'basis',*fields}:
        raise KitError('INVALID_INPUT','Задайте все размеры и углы тройника.')
    if inputs['basis'] not in ('outer','inner'):
        raise KitError('INVALID_INPUT','Выберите наружный или внутренний диаметр.')
    try:
        return dict({k:_number(inputs[k],k) for k in fields},basis=inputs['basis'])
    except (ValueError,OverflowError) as exc:
        raise KitError('INVALID_INPUT',str(exc)) from exc


def solve(inputs):
    v = parameters(inputs,FIELDS)
    if not 0 < v['A'] <= 180:
        raise KitError('INVALID_INPUT','Укажите угол между ветвями 0° < A ≤ 180°.')
    theta = radians(v['A']/2)
    c,s = cos(theta),sin(theta)
    directions = ((0.,1.,0.),(-s,-c,0.),(s,-c,0.))
    a,b = v['A']/4,90.-v['A']/2
    adapter = RidgeCylinder()
    common = {k:v[k] for k in ('basis','D','s','L')}
    members = []
    for i,(role,d,(left,right)) in enumerate(zip(SEAMS,directions,((a,a),(a,b),(b,a))),1):
        values = dict(common,H=v[f'L{i}'],C1=left,C2=right,B=v[SEAMS[role]])
        try:
            ridge = adapter.prepare(values).geometry
        except (ValueError,ArithmeticError) as exc:
            msg = str(exc).replace('H',f'L{i}')
            raise KitError('INVALID_INPUT',f'{TITLES[role]}. {msg}',role) from exc
        origin = tuple(-ridge.margin*k for k in d)
        pose = Pose(origin,(-d[1],d[0],0.),(0.,0.,1.),d)
        members.append(Member(role,adapter.key,values,pose))

    joints = []
    for m,n in zip(members,members[1:]+members[:1]):
        delta = tuple(b-a for a,b in zip(m.pose.z,n.pose.z))
        length = hypot(*delta)
        normal = tuple(t/length for t in delta)
        joints.append(HalfJoint(m.role,n.role,(0.,0.,0.),normal))
    return Layout('tee.01',v,tuple(members),tuple(joints))
