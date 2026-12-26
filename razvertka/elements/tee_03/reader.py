"""Recover the two tool axes from live, possibly reoriented sketch planes."""
from dataclasses import dataclass
import math

from ruled_lap_v24 import WindowsCom,coords,model_objects
from ..cylinder_01.reader import Measurement as Basic,TOL,shell_arcs
from ..cylinder_02.reader import read_profile


@dataclass(frozen=True)
class Measurement(Basic):
    B: float | None
    A: float | None
    C: float | None
    Q: float | None
    Z: float | None
    N: int

    @property
    def complete(self):
        return (super().complete and self.N in (1,2)
                and None not in (self.B,self.A,self.C,self.Q,self.Z))


def recover_tool(rotation,center,sign,direction=True):
    """Translate along the cylinder axis to its intersection with X = 0."""
    if not direction:
        if sign==1:
            raise ValueError('Проверьте направление оси выреза трубы.')
        rotation = 180.-rotation
    angle = rotation if sign==1 else 180.-rotation
    if not (0<angle<=90 and all(map(math.isfinite,center))):
        raise ValueError('Проверьте ориентацию цилиндрического выреза.')
    x,y,z = center
    if angle!=90.:
        z -= sign*x/math.tan(math.radians(angle))
    return angle,-sign*y,z


def check_depth(p,center,forward,reverse,direction=True):
    # Both ends must clear the trimmed material. In the run the back
    # end of the tool must remain between the two walls, even after edits.
    if not direction:
        forward,reverse = reverse,forward
    offset = center[0]/p.a
    start,end = offset-forward,offset+reverse
    r = p.diameter/2+p.thickness
    if p.sign==1:
        free = p.diameter/2-p.thickness-abs(p.offset)-p.cutter
        ok = abs(start)<free and end>(r+p.cutter*p.b)/p.a
    else:
        extent = r*p.a
        ok = start < (p.station-p.height)*p.b-extent and end > p.station*p.b+extent
    if not ok:
        raise ValueError('Проверьте глубину выреза и сохранность дальней стенки.')


def measure(snapshot,record,adapter):
    basis = record.input['basis']
    saved = dict(record.input,L=record.seam['width'])
    values = dict.fromkeys(adapter.dimensions)
    values['N'] = saved['N']
    errors = {}
    try:
        com = WindowsCom()
        q = com.query
        raw = {}
        read_profile(shell_arcs(com,snapshot,raw),raw,basis)
        for k in ('D','s','L','H'):
            values[k] = raw[k]
        b = (raw['B']+adapter.zero)%360.
        values['B'] = 0. if 360.-b<1e-9 else b
        plane = q(snapshot.roles['boreTilt'],'IPlane3DByAngle')
        direction = plane.Direction
        feat = q(snapshot.roles['boreSketch'],'IFeature7')
        edges = model_objects(com,feat,7,'IEdge')
        if len(edges)!=1 or not edges[0].IsSketchEdge or not edges[0].IsCircle:
            raise ValueError('Проверьте окружность эскиза выреза.')
        curve = edges[0].MathCurve
        center = coords(curve.GetCentre())
        a,c,z = recover_tool(plane.Angle,center,adapter.shape.sign,direction)
        values.update(A=a,C=c,Z=z,Q=curve.Radius)
        p = adapter.prepare(dict(values,basis=basis)).geometry
        cut = q(snapshot.roles['boreCut'],'ICutExtrusion')
        if not all(cut.ExtrusionType(side)==0 for side in (True,False)):
            raise ValueError('Проверьте тип выдавливания выреза.')
        check_depth(p,center,cut.Depth(True),cut.Depth(False),direction)
    except Exception as exc:
        reason = str(exc) or 'Не удалось определить кривую сопряжения.'
        errors = {k:reason for k,v in values.items() if v is None} or {'model':reason}
    changes = {k:(saved[k],v) for k,v in values.items() if v is not None and abs(saved[k]-v)>TOL}
    return Measurement(**values,basis=basis,unfolded=snapshot.unfolded,changes=changes,errors=errors)
