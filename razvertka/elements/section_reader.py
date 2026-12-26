"""Measure a straight seam wall, its two cuts and the local origin of the sheet."""
import math

from .section import TOL, read_plane


def read_wall(edges, thickness, bottom, top, stock):
    if not edges or not math.isfinite(thickness) or thickness<=TOL:
        raise ValueError('Проверьте толщину и состав профиля.')
    a = -min(point[0] for edge in edges for point in (edge.start, edge.end))
    ledge = [edge for edge in edges if not edge.arc and
             all(abs(p[0]-a-thickness)<=TOL for p in (edge.start,edge.end))]
    if len(ledge)!=1:
        raise ValueError('Не подтверждены границы полки шва.')
    low,high = sorted((ledge[0].start[1],ledge[0].end[1]))
    limits = dict(stock=stock,left=-a,right=a+thickness)
    z1,c1 = read_plane(top,top=True,**limits)
    z2,c2 = read_plane(bottom,top=False,**limits)
    h = z1-z2
    shift = z2-5.-max(0.,-(2*a+thickness)*math.tan(math.radians(c2)))
    return 2*a, dict(H=h, s=thickness, L=high-low, P=low, C1=c1, C2=c2, shift=shift)


def measure_section(snapshot, record, element, decode, measurement):
    from razvertka.kompas_v24.section import read_model
    saved = dict(record.input,L=record.seam['width'])
    values = dict.fromkeys(element.dimensions)
    shift = None
    basis = saved['basis']
    changes,errors = {},{}
    try:
        p = read_model(snapshot,decode)
        shift = p.shift
        for k in values:
            value = element.dimension(p, k, basis)
            values[k] = value
        changes = element.differences(saved, values, basis)
    except Exception as exc:
        errors['model'] = str(exc) or 'Не удалось прочитать профиль и торцы патрубка.'
    return measurement(**values,basis=basis,unfolded=snapshot.unfolded,changes=changes,errors=errors,shift=shift)
