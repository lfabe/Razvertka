"""Recover ID 271 using redundant cuts and the measured heights of all sectors."""
import math

from razvertka.composite.inspect import Conflict, DimensionConflict
from razvertka.composite.model import KitError
from razvertka.composite.round_members import check_forward, outer, read_common, slope
from ..cylinder_01.reader import TOL
from .geometry import MAX_SECTORS, RadiusError, roles, seams, solve


def recover(measured: dict, basis: str) -> dict:
    count = len(measured)-2
    if not 1 <= count <= MAX_SECTORS:
        raise KitError('INCOMPLETE', 'Нужны два конца и хотя бы один средний сектор.')
    first, *middle, last = roles(count)
    actual, conflicts = read_common(measured, basis, seams(count))
    actual['m'] = count
    angles = {r: measured[r].A for r in (first, last)}
    angles.update({f'{r}.{k}': getattr(measured[r], k) for r in middle for k in ('A1', 'A2')})
    low, high = min(angles.values()), max(angles.values())
    radius = max(map(outer, measured.values()))/2
    if (low <= 0 or high*2*(count+1) > 180+TOL or high-low > TOL
            or radius*abs(slope(high)-slope(low)) > TOL):
        conflicts['A'] = Conflict('Углы срезов не задают общий поворот отвода.', angles)
    wrong = {r: measured[r].A3 for r in middle
             if abs(measured[r].A3) > TOL
             or radius*math.radians(abs(measured[r].A3))*slope(measured[r].A2) > TOL}
    if wrong:
        conflicts['A3'] = Conflict('Второй срез сектора должен быть повёрнут на 0°.', wrong)
    if 'A' not in conflicts and not wrong:
        actual['A'] = min(180., measured[first].A*2*(count+1))
        t = slope(actual['A']/(2*(count+1)))
        radii = {r: measured[r].H/(2*t)-outer(measured[r])/2 for r in middle}
        if max(radii.values())-min(radii.values()) > TOL:
            conflicts['R'] = Conflict('По высотам секторов получены разные радиусы R.', radii)
        else:
            actual['R'] = radii[middle[0]]
            for key, role in (('L1', first), ('L2', last)):
                m = measured[role]
                length = m.H-(actual['R']+outer(m)/2)*t
                if length < -TOL:
                    conflicts[key] = Conflict(f'Прямой участок {key} получился отрицательным.', {role: length})
                else:
                    actual[key] = max(0., length)
    if conflicts:
        raise DimensionConflict(actual, conflicts)
    try:
        layout = solve(actual)
    except RadiusError as exc:
        del actual['R']
        raise DimensionConflict(actual, {'R': Conflict(str(exc), radii)}) from exc
    check_forward(layout, measured)
    return actual
