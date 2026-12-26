"""The retained part lies above z = margin + max(-x,y), below the free rim."""
from dataclasses import dataclass
import math

from ..cylinder_01.reader import TOL
from ..cylinder_02.geometry import RotatedShell


@dataclass(frozen=True)
class Corner(RotatedShell):
    seam_angle: float = 0.
    shift: float = 0.
    rotation = 90.

    def __post_init__(self):
        super().__post_init__()
        if type(self.seam_angle) not in (int,float) or not 0 <= self.seam_angle < 360:
            raise ValueError('Положение шва должно быть в пределах 0° ≤ B < 360°.')
        if not math.isfinite(self.shift) or self.shift+5. <= TOL:
            raise ValueError('Заготовка не перекрывает обе плоскости срезов.')
        if self.low <= TOL:
            raise ValueError('Срез достигает прямого торца. Увеличьте H или сместите шов B.')

    @property
    def margin(self):
        return self.diameter/2 + self.thickness + 5. + self.shift

    @property
    def stock(self):
        return self.margin + self.height

    def height_at(self,x,y):
        return self.height - max(-x,y)

    @property
    def low(self):
        # The two affine heights can each reach a minimum on one of the
        # tangent arcs, not necessarily on the nominal cylinder.
        limit = self.diameter/2
        for arc in self.profile():
            for x,y in (arc['start'],arc['end']):
                limit = max(limit,-x,y)
            cx,cy = arc['center']
            for angle,offset in ((180.,-cx),(90.,cy)):
                if (angle-arc['start_deg']) % 360 <= arc['sweep_deg']:
                    limit = max(limit,offset+arc['radius'])
        return self.height-limit

    def contour(self,second):
        e = self.diameter/2 + self.thickness + 10.
        rim = ([(0.,u,self.margin+u) for u in (-e,e)] if second else
               [(u,0.,self.margin-u) for u in (-e,e)])
        top = max(self.stock,self.margin+e) + e
        return rim + [(x,y,top) for x,y,_ in reversed(rim)]

    def crests(self,inner):
        """Neutral stations and material heights where the planes intersect."""
        offset = 0.
        points = []
        for arc in self.profile():
            cx,cy = arc['center']
            neutral = arc['radius']-self.thickness/2
            radius = arc['radius'] - (self.thickness if inner else 0.)
            sweep = math.radians(arc['sweep_deg'])
            start = math.radians(arc['start_deg'])
            ratio = -(cx+cy)/(math.sqrt(2.)*radius)
            if abs(ratio)<=1.:
                delta = math.acos(ratio)
                for angle in (math.pi/4-delta, math.pi/4+delta):
                    t = (angle-start) % math.tau
                    if math.tau-t < 1e-10:
                        t = 0.
                    if t <= sweep+1e-10:
                        points.append((offset+neutral*t,self.height+cx+radius*math.cos(angle)))
            offset += neutral*sweep
        peaks = []
        for point in sorted(points):
            if not peaks or point[0]-peaks[-1][0]>1e-7:
                peaks.append(point)
        return peaks
