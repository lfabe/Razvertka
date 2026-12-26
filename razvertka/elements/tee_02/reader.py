"""Measure the common axis intercept of two cuts made from one side."""
from dataclasses import dataclass
import math

from ruled_lap_v24 import WindowsCom
from ..cylinder_01.reader import TOL, Measurement as Basic, shell_arcs
from ..cylinder_02.reader import read_cut, read_profile
from ..cylinder_03.reader import read_sketches
from .geometry import Corner


@dataclass(frozen=True)
class Measurement(Basic):
    B: float | None
    shift: float | None

    @property
    def complete(self):
        return super().complete and self.B is not None and self.shift is not None

    @property
    def margin(self):
        return self.D/2 + (self.s if self.basis=='inner' else 0.) + self.s + 5. + self.shift


def read_sections(first,second,stock,radius,thickness):
    def align(point):
        x,y,z = point
        return -y,x,z

    rotated = [(align(a),align(b)) for a,b in second]
    heights = []
    for sketch in (first,rotated):
        upper,angle = read_cut(sketch,stock,radius,thickness)
        slope = math.tan(math.radians(angle))
        if abs(angle-45.)>TOL or abs(slope-1.)*(radius+thickness)>TOL:
            raise ValueError('Оба среза звена должны образовывать угол 45°.')
        heights.append(upper-radius*slope)
    if abs(heights[0]-heights[1])>TOL:
        raise ValueError('Плоскости срезов должны пересекаться на оси звена.')
    h = heights[0]
    return h,stock-h-radius-thickness-5.


def measure(snapshot,record):
    basis = record.input['basis']
    saved = dict(record.input,L=record.seam['width'])
    values = dict.fromkeys(('D','H','s','L','B'))
    errors = {}
    shift = None
    try:
        com = WindowsCom()
        raw = {}
        base = read_profile(shell_arcs(com,snapshot,raw),raw,basis)
        for key in ('D','s','L','B'):
            values[key] = raw[key]
        edges = read_sketches(com,snapshot,base)
        h,shift = read_sections(*edges,raw['H'],base.diameter/2,base.thickness)
        Corner(base.diameter,h,base.thickness,base.lap,values['B'],shift)
        values['H'] = h
    except Exception as exc:
        reason = str(exc) or 'Проверьте оба среза звена тройника.'
        errors = {k:reason for k,v in values.items() if v is None} or {'model':reason}
    changes = {k:(saved[k],v) for k,v in values.items() if v is not None and abs(v-saved[k])>TOL}
    return Measurement(**values,basis=basis,unfolded=snapshot.unfolded,changes=changes,
                       errors=errors,shift=shift)
