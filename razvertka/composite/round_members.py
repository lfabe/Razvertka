"""Shared readback for kits of standard round pipes."""
from dataclasses import replace
import math

from razvertka.catalog import application_catalog
from razvertka.elements.cylinder_01.reader import TOL
from .inspect import Conflict
from .model import KitError


def outer(m):
    return m.D + (2*m.s if m.basis == 'inner' else 0.)


def slope(angle):
    return math.tan(math.radians(angle))


def _check(role, m, extra):
    fields = ('D', 'H', 'L', 's', 'B') + extra
    if (not m.complete or m.basis not in ('outer', 'inner') or
            any(type(getattr(m, k, None)) not in (int, float) or not math.isfinite(getattr(m, k))
                for k in fields)):
        raise KitError('INCOMPLETE', 'Не удалось измерить все размеры звена.', role)
    if m.unfolded:
        raise KitError('UNFOLDED', 'Сверните звено и сохраните его перед изменением.', role)


def read_common(measured, basis, seams, *, extra=None):
    if measured.keys() != seams.keys() or basis not in ('outer', 'inner'):
        raise KitError('INCOMPLETE', 'Проверьте состав звеньев и базу диаметра.')
    first, *_, last = seams
    for role, m in measured.items():
        fields = extra or (('A',) if role in (first,last) else ('A1','A2','A3','shift'))
        _check(role, m, fields)
    actual = {'basis': basis, **{field: measured[role].B for role, field in seams.items()}}
    conflicts = {}
    for key, label in (('s', 'Толщина'), ('L', 'Нахлёст'), ('D', 'Наружный диаметр')):
        values = {r: outer(m) if key == 'D' else getattr(m, key) for r, m in measured.items()}
        if max(values.values())-min(values.values()) > TOL:
            conflicts[key] = Conflict(f'{label} различается по звеньям.', values)
        elif key == 'D' and basis == 'inner':
            if 's' in actual:
                actual[key] = values[first]-2*actual['s']
        else:
            actual[key] = values[first]
    return actual, conflicts


def check_forward(layout, measured):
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


def with_shifts(layout, shifts):
    """Move each local 203 origin opposite its own measured stock allowance."""
    members = []
    for m in layout.members:
        if m.key == 'cylinder.03':
            shift = shifts[m.role]
            if not math.isfinite(shift) or shift + 5. <= 0:
                raise KitError('INVALID_INPUT', 'Припуск не перекрывает срез.', m.role)
            m = replace(m, pose=replace(m.pose, origin=m.pose.point((0., 0., -shift))))
        members.append(m)
    return replace(layout, members=tuple(members))


def span(layout):
    def width(v):
        if 'D' in v:
            return v['D']
        if 'n' in v:
            radius = v['R']
            if v['basis']=='inscribed':
                radius /= math.cos(math.pi/v['n'])
            return 2*(radius+v['s'])
        return max(v['A'],v['B'])+3*v['s']

    return max(max(m.inputs['H'], width(m.inputs), math.hypot(*m.pose.origin))
               for m in layout.members)


class RoundKit:
    @staticmethod
    def requires_sync(origin, measurements):
        return any(set(m.changes) - ({'B'} if role == origin else set())
                   for role, m in measurements.items())

    @staticmethod
    def moved(actual, expected, layout):
        length = span(layout)
        points = ((0., 0., 0.), (length, 0., 0.), (0., length, 0.), (0., 0., length))
        # A sub-tolerance translation can still penetrate an adjacent shell.
        return any(math.dist(actual.point(p), expected.point(p)) > 1e-8 for p in points)
