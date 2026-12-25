"""Recover assembly dimensions from the three folded pipe measurements, in mm."""
from dataclasses import replace
import math

from razvertka.catalog import application_catalog
from razvertka.composite.inspect import Conflict, DimensionConflict
from razvertka.composite.model import KitError
from ..cylinder_01.reader import TOL
from .geometry import solve


SEAMS = {'left': 'B1', 'middle': 'B2', 'right': 'B3'}


def _outer(m):
    return m.D + (2*m.s if m.basis == 'inner' else 0.)


def _tan(angle):
    return math.tan(math.radians(angle))


def _check(role, m):
    fields = ('D', 'H', 'L', 's', 'B') + (('A1', 'A2', 'A3', 'shift') if role == 'middle' else ('A',))
    if (not m.complete or m.basis not in ('outer', 'inner') or
            any(type(getattr(m, k)) not in (int, float) or not math.isfinite(getattr(m, k))
                for k in fields)):
        raise KitError('INCOMPLETE', 'Не удалось измерить все размеры звена.', role)
    if m.unfolded:
        raise KitError('UNFOLDED', 'Сверните звено и сохраните его перед изменением.', role)


def _check_forward(actual, measured):
    layout = solve(actual)
    catalog = application_catalog()
    for member in layout.members:
        m = measured[member.role]
        element = catalog.get(member.key)
        expected = element.prepare(dict(member.inputs))
        # A change of displayed basis cannot change the physical diameter.
        diameter = expected.geometry.diameter - (2*m.s if m.basis == 'inner' else 0.)
        local = element.prepare(dict(member.inputs, basis=m.basis, D=diameter))
        if not element.matches(m, local):
            raise KitError('INCONSISTENT', 'Прямой расчёт не воспроизводит размеры.', member.role)


def recover(measured: dict, basis: str) -> dict:
    if measured.keys() != SEAMS.keys() or basis not in ('inner', 'outer'):
        raise KitError('INCOMPLETE', 'Для «Утки» нужны три звена и база диаметра.')
    for role, m in measured.items():
        _check(role, m)
    left, middle, right = (measured[k] for k in SEAMS)
    actual = {'basis': basis, **{field: measured[role].B for role, field in SEAMS.items()}}
    conflicts = {}
    for key, label in (('s', 'Толщина'), ('L', 'Нахлёст'), ('D', 'Наружный диаметр')):
        values = {r: _outer(m) if key == 'D' else getattr(m, key) for r, m in measured.items()}
        if max(values.values())-min(values.values()) > TOL:
            conflicts[key] = Conflict(f'{label} различается по звеньям.', values)
        elif key == 'D' and basis == 'inner':
            if 's' in actual:
                actual[key] = values['left']-2*actual['s']
        else:
            actual[key] = values['left']

    # Each straight length is local even when the common diameter is disputed.
    actual['L1'] = left.H - _outer(left)/2*_tan(left.A)
    actual['L2'] = right.H - _outer(right)/2*_tan(right.A)
    angles = {'left': left.A, 'middle.A1': middle.A1, 'middle.A2': middle.A2, 'right': right.A}
    low, high = min(angles.values()), max(angles.values())
    radius = max(map(_outer, measured.values()))/2
    if (not 0 < low <= high < 45 or high-low > TOL or
            radius*abs(_tan(high)-_tan(low)) > TOL):
        conflicts['A'] = Conflict('Углы срезов не задают единый подъём. Укажите H и L3.', angles)
    rotation = abs(middle.A3-180.)
    if rotation > TOL or radius*math.radians(rotation)*_tan(middle.A2) > TOL:
        conflicts['A3'] = Conflict('Требуется поворот 180°. Подтвердите H и L3.',
                                   {'middle': middle.A3})
    if 'A' not in conflicts and 'A3' not in conflicts:
        length = middle.H - _outer(middle)*_tan(middle.A1)
        angle = math.radians(2*middle.A1)
        actual['H'] = length*math.sin(angle)
        actual['L3'] = actual['L1'] + actual['L2'] + length*math.cos(angle)
    if conflicts:
        raise DimensionConflict(actual, conflicts)
    _check_forward(actual, measured)
    return actual


def with_shift(layout, shift):
    """The local origin of 203 moves opposite its measured stock allowance."""
    members = []
    for m in layout.members:
        if m.role == 'middle':
            if shift + 5. <= 0:
                raise KitError('INVALID_INPUT', 'Припуск не перекрывает срез.', m.role)
            m = replace(m, pose=replace(m.pose, origin=m.pose.point((0., 0., -shift))))
        members.append(m)
    return replace(layout, members=tuple(members))
