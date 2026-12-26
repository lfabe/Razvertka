"""Recover the common included angle independently from all six plane slopes."""
from razvertka.composite.inspect import Conflict, DimensionConflict
from razvertka.composite.model import KitError
from razvertka.composite.round_members import check_forward,outer,read_common,slope
from ..cylinder_01.reader import TOL
from .geometry import SEAMS,solve


def recover(measured,basis):
    actual,conflicts = read_common(measured,basis,SEAMS,extra=('C1','C2','margin'))
    cuts = {}
    angles = {}
    for i,role in enumerate(SEAMS,1):
        m = measured[role]
        if m.margin <= TOL or not (0 <= m.C1 < 90 and 0 <= m.C2 < 90):
            raise KitError('INCOMPLETE','Проверьте срезы звена тройника.',role)
        actual[f'L{i}'] = m.H
        for k in ('C1','C2'):
            key = f'{role}.{k}'
            cuts[key] = value = getattr(m,k)
            angles[key] = 180.-2*value if key in ('leg2.C2','leg3.C1') else 4*value
    low,high = min(angles.values()),max(angles.values())
    radius = max(outer(m)/2+m.s for m in measured.values())
    # Convert both possible cuts back to elevations on the actual outer envelope.
    if (not 0 < low <= high <= 180.+1e-9 or high-low>TOL or
            radius*max(slope(high/4)-slope(low/4),slope(90.-low/2)-slope(90.-high/2))>TOL):
        conflicts['A'] = Conflict('Углы срезов не задают общий угол A.',cuts)
    else:
        # Two measured straight half-cuts identify the exact limit. atan2 of
        # the other slopes may give 44.99999999999999° for a 45° sketch.
        straight = cuts['leg2.C2'] == cuts['leg3.C1'] == 0.
        actual['A'] = 180. if straight else min(180.,angles['leg1.C1'])
    if conflicts:
        raise DimensionConflict(actual,conflicts)
    check_forward(solve(actual),measured)
    return actual
