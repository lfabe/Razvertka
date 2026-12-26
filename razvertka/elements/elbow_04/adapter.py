"""Read and edit an assembly of two 202 ends and a fixed number of 216 sectors."""
from dataclasses import replace
import math

from razvertka.composite.inspect import Conflict,DimensionConflict
from razvertka.composite.model import KitError
from razvertka.composite.round_members import RoundKit,outer
from ..cone_06.adapter import Cone6
from ..cylinder_02.adapter import ObliqueCylinder
from ..elbow_01.geometry import MAX_SECTORS,roles,seams,titles
from .geometry import DIMENSIONS,extensions,solve


def _cone(m):
    data = {k:getattr(m,k) for k in Cone6.dimensions}
    p = Cone6().prepare(dict(data,basis=m.basis)).geometry
    return replace(p,shift=m.shift)


def _check(role,m):
    cone = role.startswith('sector')
    fields = (*Cone6.dimensions,'stock','shift') if cone else ObliqueCylinder.dimensions
    if (not m.complete or m.basis not in ('outer','inner') or m.unfolded
            or any(type(getattr(m,k,None)) not in (int,float)
                   or not math.isfinite(getattr(m,k)) for k in fields)):
        raise KitError('INCOMPLETE','Проверьте размеры звена и его свёрнутое состояние.',role)


def _recover(measured,basis):
    n = len(measured)-2
    if (not 1<=n<=MAX_SECTORS or basis not in ('outer','inner')
            or measured.keys()!=set(roles(n))):
        raise KitError('INCOMPLETE','Проверьте концевые цилиндры и все конические секторы.')
    for role,m in measured.items():
        _check(role,m)
    first,*middle,last = roles(n)
    inlet,outlet = measured[first],measured[last]
    pipes = [_cone(measured[k]) for k in middle]
    r,q = outer(inlet)/2,outer(outlet)/2
    h = math.radians(inlet.A+pipes[0].tilt)
    angle = math.degrees(2*n*h)
    if not 0<angle<=180.+1e-8:
        raise KitError('INCONSISTENT','Углы срезов не задают общий поворот отвода.')
    beta = math.atan(pipes[0].k)
    a,b = extensions(r,q,h,beta)
    # Sum the cut-to-cut axial distances. Only the two mixed junctions
    # remain after subtracting the shifts of the internal planes.
    length = math.fsum(p.axial for p in pipes)
    axial = length+(r-q)*math.sin(beta)/(1+math.cos(beta)*math.cos(h))
    values = dict(basis=basis,m=n,C=min(180.,angle),R=(axial-a-b)/(2*n*math.sin(h)),
                  D=2*r,d=2*q,l4=inlet.H-2*r*math.tan(math.radians(inlet.A)),
                  l1=outlet.H-2*q*math.tan(math.radians(outlet.A)))
    values.update({k:measured[role].B for role,k in seams(n).items()})
    conflicts = {}
    for key in ('s','L'):
        group = {role:getattr(m,key) for role,m in measured.items()}
        if max(group.values())-min(group.values())>.001:
            conflicts[key] = Conflict(f'Проверьте {key} всех звеньев.',group)
        else:
            values[key] = group[first]
    if basis=='inner':
        values.update(D=2*(r-inlet.s),d=2*(q-outlet.s))
    # Check all outer cuts even when a common gauge or lap must be chosen
    # in the form. The angles do not depend on either sheet parameter.
    check = dict(values,basis='outer',D=2*r,d=2*q,
                 s=min(m.s for m in measured.values()),L=min(m.L for m in measured.values()))
    for member in solve(check).members:
        m = measured[member.role]
        element = Cone6() if member.key==Cone6.key else ObliqueCylinder()
        data = dict(member.inputs,s=m.s,L=m.L)
        if m.basis=='inner':
            step = element.prepare(data).geometry.step if member.key==Cone6.key else m.s
            for key in ('D','d') if member.key==Cone6.key else ('D',):
                data[key] -= 2*step
            data['basis'] = m.basis
        match = element.matches(m,element.prepare(data))
        if not match or (member.key==ObliqueCylinder.key and abs(m.A-data['A'])>1e-8):
            raise KitError('INCONSISTENT','Срезы и диаметры не образуют единый отвод.',member.role)
    if conflicts:
        raise DimensionConflict(values,conflicts)
    return values


class Diffuser(RoundKit):
    key = 'elbow.04'
    group = 'Отводы'
    title = 'Отвод составной тип 4'
    algorithm = 1
    seam_rotates_member = True
    prepare = staticmethod(solve)

    def form(self,measurement=None):
        from .form import DiffuserForm
        return DiffuserForm(self,measurement)

    def suffixes(self,inputs):
        return titles(inputs['m'])

    def editable_fields(self,role,inputs):
        fields = seams(inputs['m'])
        if role=='root':
            return ('basis','m',*DIMENSIONS,*fields.values())
        if role not in fields:
            raise KitError('UNVERIFIED_LINK','Неизвестное звено отвода.',role)
        return (fields[role],)

    def recover(self,measured,basis):
        try:
            return _recover(measured,basis)
        except (ValueError,ArithmeticError) as exc:
            raise KitError('INCOMPLETE',str(exc)) from exc

    def plan_change(self,inputs,measurements):
        layout = solve(inputs)
        if measurements.keys()!=set(roles(layout.inputs['m'])):
            raise KitError('INVALID_INPUT','Для другого числа секторов создайте новый комплект.')
        members = []
        for member in layout.members:
            m = measurements[member.role]
            _check(member.role,m)
            if member.key==Cone6.key:
                try:
                    original = _cone(m)
                    p = Cone6().prepare(dict(member.inputs)).geometry
                    stock = replace(p,shift=m.shift,extra=m.stock-original.stock)
                except (ValueError,ArithmeticError) as exc:
                    label = self.suffixes(layout.inputs)[member.role]
                    raise KitError('INVALID_INPUT',f'{label.capitalize()}. {exc}',member.role) from exc
                pose = replace(member.pose,origin=member.pose.point((0.,0.,-m.shift)))
                member = replace(member,pose=pose,extra=stock.extra)
            members.append(member)
        return replace(layout,members=tuple(members))
