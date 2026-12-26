"""ID 271. Centreline tangents and common mitre planes of a segmented elbow."""
import math

from razvertka.composite.model import Joint, KitError, Layout, Member, Pose
from ..cylinder_01.adapter import _number
from ..cylinder_02.adapter import ObliqueCylinder
from ..cylinder_03.adapter import DoubleCylinder


DIMENSIONS = ('D', 's', 'L', 'R', 'A', 'L1', 'L2')
MAX_SECTORS = 99


class RadiusError(KitError):
    """Valid individual members need more clearance around the axis of the turn."""


def sector_count(value):
    try:
        number = _number(value, 'm')
        if 1 <= number <= MAX_SECTORS and number == int(number):
            return int(number)
    except (ValueError, OverflowError):
        pass
    raise KitError('INVALID_INPUT', f'Число средних секторов m должно быть целым от 1 до {MAX_SECTORS}.')


def roles(m):
    return ('inlet', *(f'sector{i:02}' for i in range(1, sector_count(m)+1)), 'outlet')


def seams(m):
    return {role: f'B{i}' for i, role in enumerate(roles(m), 1)}


def titles(m):
    return {r: ('вход' if r == 'inlet' else 'выход' if r == 'outlet' else f'сектор {r[6:]}')
            for r in roles(m)}


def _inputs(inputs):
    if type(inputs) is not dict or inputs.get('basis') not in ('inner', 'outer'):
        raise KitError('INVALID_INPUT', 'Укажите базу диаметра.')
    m = sector_count(inputs.get('m'))
    fields = (*DIMENSIONS, *seams(m).values())
    if set(inputs) != {'basis', 'm', *fields}:
        raise KitError('INVALID_INPUT', 'Укажите размеры отвода и положение шва каждого звена.')
    try:
        v = {k: _number(inputs[k], k) for k in fields}
    except (ValueError, OverflowError) as exc:
        raise KitError('INVALID_INPUT', str(exc)) from exc
    if not 0 < v['A'] <= 180:
        raise KitError('INVALID_INPUT', 'Для поворота задайте 0° < A ≤ 180°.')
    if min(v['L1'], v['L2']) < 0:
        raise KitError('INVALID_INPUT', 'Прямые участки L1 и L2 не могут быть отрицательными.')
    if v['R'] <= v['D']/2 + (v['s'] if inputs['basis'] == 'inner' else 0.):
        raise RadiusError('INVALID_INPUT', 'Радиус R должен быть больше наружного радиуса трубы.')
    return dict(v, m=m, basis=inputs['basis'])


def _radial(angle):
    return (math.cos(angle), math.sin(angle), 0.)


def _tangent(angle):
    return (-math.sin(angle), math.cos(angle), 0.)


def _advance(point, axis, length):
    return tuple(c + length*d for c, d in zip(point, axis))


def _clearance(part, radius, role, title):
    # L1 or L2 can leave a straight rim even if its lip crosses the centre
    # of a 180 degree turn. Check the actual extrema, including both ramps.
    for arc in part.profile():
        left = min(arc['start'][0], arc['end'][0])
        if (180-arc['start_deg']) % 360 <= arc['sweep_deg']:
            left = min(left, arc['center'][0]-arc['radius'])
        if radius+left <= .001:
            raise RadiusError('INVALID_INPUT',
                              f'{title.capitalize()}. Нахлёст доходит до центра изгиба. '
                              'Увеличьте R или поверните шов.', role)


def solve(inputs: dict) -> Layout:
    v = _inputs(inputs)
    m, radius = v['m'], v['R']
    order = roles(m)
    labels = titles(m)
    a = v['A']/(2*(m+1))
    t = math.radians(a)
    r = v['D']/2 + (v['s'] if v['basis'] == 'inner' else 0.)
    rise = (radius+r)*math.tan(t)
    joints = []
    for i, (first, second) in enumerate(zip(order, order[1:])):
        angle = (2*i+1)*t
        center = tuple(x*radius/math.cos(t) for x in _radial(angle))
        joints.append(Joint(first, second, center, _tangent(angle)))

    common = {k: v[k] for k in ('basis', 'D', 's', 'L')}
    end, sector = ObliqueCylinder(), DoubleCylinder()
    members = []
    for i, role in enumerate(order):
        x = _radial(2*i*t)
        tangent = _tangent(2*i*t)
        sign = -1. if i == 0 else 1.
        z = tuple(d*sign for d in tangent)
        y = (0., 0., -sign)
        b = v[f'B{i+1}']
        if i in (0, m+1):
            adapter = end
            straight = v['L1'] if i == 0 else v['L2']
            fields = dict(common, A=a, H=straight+rise, B=b)
        else:
            adapter = sector
            fields = dict(common, A1=a, A2=a, A3=0., H=2*rise, B=b)
        try:
            part = adapter.prepare(fields).geometry
            _clearance(part, radius, role, labels[role])
        except (ValueError, ArithmeticError) as exc:
            raise KitError('INVALID_INPUT', f'{labels[role].capitalize()}. {exc}', role) from exc
        if adapter is end:
            # Local Z of a 202 runs from the mitre towards the free edge.
            origin = _advance(tuple(radius*u for u in x), z, straight-part.stock)
        else:
            origin = _advance(joints[i-1].center, z, -part.margin-r*math.tan(t))
        members.append(Member(role, adapter.key, fields, Pose(origin, x, y, z)))
    return Layout('elbow.01', v, tuple(members), tuple(joints))
