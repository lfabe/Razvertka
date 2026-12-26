"""Recover assembly dimensions from the three folded pipe measurements, in mm."""
import math

from razvertka.composite.inspect import Conflict, DimensionConflict
from razvertka.composite.round_members import check_forward, outer, read_common, slope, with_shifts
from ..cylinder_01.reader import TOL
from .geometry import solve


SEAMS = {'left': 'B1', 'middle': 'B2', 'right': 'B3'}


def recover(measured: dict, basis: str) -> dict:
    actual, conflicts = read_common(measured, basis, SEAMS)
    left, middle, right = (measured[k] for k in SEAMS)
    # Each straight length is local even when the common diameter is disputed.
    actual['L1'] = left.H - outer(left)/2*slope(left.A)
    actual['L2'] = right.H - outer(right)/2*slope(right.A)
    angles = {'left': left.A, 'middle.A1': middle.A1, 'middle.A2': middle.A2, 'right': right.A}
    low, high = min(angles.values()), max(angles.values())
    radius = max(map(outer, measured.values()))/2
    if (not 0 < low <= high < 45 or high-low > TOL or
            radius*abs(slope(high)-slope(low)) > TOL):
        conflicts['A'] = Conflict('Углы срезов не задают единый подъём. Укажите H и L3.', angles)
    rotation = abs(middle.A3-180.)
    if rotation > TOL or radius*math.radians(rotation)*slope(middle.A2) > TOL:
        conflicts['A3'] = Conflict('Требуется поворот 180°. Подтвердите H и L3.',
                                   {'middle': middle.A3})
    if 'A' not in conflicts and 'A3' not in conflicts:
        length = middle.H - outer(middle)*slope(middle.A1)
        angle = math.radians(2*middle.A1)
        actual['H'] = length*math.sin(angle)
        actual['L3'] = actual['L1'] + actual['L2'] + length*math.cos(angle)
    if conflicts:
        raise DimensionConflict(actual, conflicts)
    check_forward(solve(actual), measured)
    return actual


def with_shift(layout, shift):
    return with_shifts(layout, {'middle': shift})
