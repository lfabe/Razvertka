"""Tangential segmented elbows made of straight sections with a flat seam wall."""
from dataclasses import replace
import math

from razvertka.elements.cylinder_01.adapter import _number
from razvertka.elements.elbow_01.geometry import MAX_SECTORS, roles, sector_count, titles
from razvertka.elements.section import TOL
from .inspect import Conflict, DimensionConflict
from .model import Joint, KitError, Layout, Member, Pose
from .round_members import RoundKit, slope


def seams(m):
    return {role:f'P{i}' for i,role in enumerate(roles(m),1)}


def shifted(layout, shifts):
    members = []
    for member in layout.members:
        z = shifts[member.role]
        if not math.isfinite(z) or 5.+z<=TOL:
            raise KitError('INVALID_INPUT','Припуск не перекрывает срез.',member.role)
        origin = member.pose.point((0.,0.,-z))
        members.append(replace(member,pose=replace(member.pose,origin=origin)))
    return replace(layout,members=tuple(members))


def radial(angle):
    return math.cos(angle),math.sin(angle),0.


def tangent(angle):
    return -math.sin(angle),math.cos(angle),0.


def _clears_axis(radius,section):
    # Decimal input and the inverse tangent calculation can land on
    # opposite sides of exactly 0.001 mm. Exclude equality in both paths.
    limit = section.A/2+section.s+TOL
    return radius>limit+8*math.ulp(limit)


class SectionElbow:
    group = 'Отводы'
    algorithm = 1
    moved = staticmethod(RoundKit.moved)

    def suffixes(self, inputs):
        return titles(inputs['m'])

    def editable_fields(self, role, inputs):
        positions = seams(inputs['m'])
        if role=='root':
            return ('basis','m',*self.dimensions,*positions.values())
        if role not in positions:
            raise KitError('UNVERIFIED_LINK','Неизвестное звено отвода.',role)
        return (positions[role],)

    @staticmethod
    def requires_sync(origin, measurements):
        return any(set(m.changes)-({'P'} if r==origin else set()) for r,m in measurements.items())

    def plan_change(self, inputs, measurements):
        layout = self.prepare(inputs)
        if measurements.keys()!=set(roles(layout.inputs['m'])):
            raise KitError('INVALID_INPUT','Для другого числа секторов создайте новый комплект.')
        return shifted(layout,{k:m.shift for k,m in measurements.items()})

    def _inputs(self, inputs):
        if type(inputs) is not dict or inputs.get('basis') not in self.pipe.bases:
            raise KitError('INVALID_INPUT','Укажите базу размеров сечения.')
        m = sector_count(inputs.get('m'))
        if inputs.keys()!=set(self.editable_fields('root',inputs)):
            raise KitError('INVALID_INPUT','Укажите размеры отвода и положение каждого шва.')
        try:
            values = {k:_number(inputs[k],k) for k in (*self.dimensions,*seams(m).values())}
        except (ValueError,ArithmeticError) as exc:
            raise KitError('INVALID_INPUT',str(exc)) from exc
        if not 0.<values['C']<=180.:
            raise KitError('INVALID_INPUT','Угол поворота должен быть больше 0° и не больше 180°.')
        if min(values['L1'],values['L2'])<0.:
            raise KitError('INVALID_INPUT','Длины L1 и L2 не могут быть отрицательными.')
        return dict(values,m=m,basis=inputs['basis'])

    @property
    def common(self):
        return tuple(k for k in self.pipe.dimensions if k not in ('P','C1','C2','H'))

    @staticmethod
    def assembly_field(key):
        return key

    def prepare(self, inputs):
        v = self._inputs(inputs)
        m,R = v['m'],v['R']
        a = v['C']/(2*(m+1))
        t = math.radians(a)
        if t<=0.:
            raise KitError('INVALID_INPUT','Слишком малый угол сектора.')
        common = {k:v[self.assembly_field(k)] for k in ('basis',*self.common)}
        labels = titles(m)
        order = roles(m)
        try:
            section = self.pipe.prepare(dict(common,P=v['P1'],H=1.,C1=0.,C2=0.)).geometry
        except (ValueError,ArithmeticError) as exc:
            raise KitError('INVALID_INPUT',f'Вход. {exc}','inlet') from exc
        r = section.A/2
        if not _clears_axis(R,section):
            raise KitError('INVALID_INPUT','Полка доходит до центра изгиба. Увеличьте R.')
        rise = (R+r)*math.tan(t)
        joints = []
        for i,(first,second) in enumerate(zip(order,order[1:])):
            angle = (2*i+1)*t
            center = tuple(R*u/math.cos(t) for u in radial(angle))
            joints.append(Joint(first,second,center,tangent(angle)))
        members = []
        for i,role in enumerate(order):
            height = rise+v['L1'] if not i else rise+v['L2'] if i==m+1 else 2*rise
            fields = dict(common,H=height,P=v[f'P{i+1}'],C1=a if i<=m else 0.,C2=a if i else 0.)
            try:
                p = self.pipe.prepare(fields).geometry
            except (ValueError,ArithmeticError) as exc:
                raise KitError('INVALID_INPUT',f'{labels[role].capitalize()}. {exc}',role) from exc
            radial_axis,z = radial(2*i*t),tangent(2*i*t)
            x = tuple(-u for u in radial_axis)
            # The seam faces the bend centre. +Y of every sketch is assembly +Z.
            first_center = (joints[i-1].center if i else (R,-v['L1'],0.))
            low = p.limits(0.)[0]
            origin = tuple(u-low*d for u,d in zip(first_center,z))
            members.append(Member(role,self.pipe.key,fields,Pose(origin,x,(0.,0.,1.),z)))
        return Layout(self.key,v,tuple(members),tuple(joints))

    def recover(self, measured, basis):
        count = len(measured)-2
        if (not 1<=count<=MAX_SECTORS or set(roles(count))!=measured.keys()
                or basis not in self.pipe.bases):
            raise KitError('INCOMPLETE','Проверьте состав и базу размеров отвода.')
        first,*middle,last = roles(count)
        positions = seams(count)
        actual = dict(basis=basis,m=count)
        parts,conflicts = {},{}
        for role,m in measured.items():
            if m.unfolded:
                raise KitError('UNFOLDED','Сверните звено и сохраните его перед изменением.',role)
            if (not m.complete or m.basis not in self.pipe.bases or
                any(type(getattr(m,k,None)) not in (float,int) or not math.isfinite(getattr(m,k))
                    for k in (*self.pipe.dimensions,'shift'))):
                raise KitError('INCOMPLETE','Не удалось измерить все размеры звена.',role)
            try:
                parts[role] = self.pipe.geometry({k:getattr(m,k) for k in self.pipe.dimensions},m.basis)
            except (ValueError,ArithmeticError) as exc:
                raise KitError('INCOMPLETE',str(exc),role) from exc
            actual[positions[role]] = m.P

        for k in self.common:
            field = self.assembly_field(k)
            values = {r:self.pipe.dimension(p,k,basis) for r,p in parts.items()}
            if max(values.values())-min(values.values())>TOL:
                conflicts[field] = Conflict(f'Размер {field} различается по звеньям.',values)
            else:
                actual[field] = values[first]
        angles = {}
        for r,p in parts.items():
            if r!=last:
                angles[r+'.C1'] = p.C1
            if r!=first:
                angles[r+'.C2'] = p.C2
        lo,hi = min(angles.values()),max(angles.values())
        span = max(p.A+p.s for p in parts.values())
        if (lo<=0. or slope(lo)<=0. or hi*2*(count+1)>180.+TOL or hi-lo>TOL
                or span*abs(slope(hi)-slope(lo))>TOL
                or any(abs(v)>TOL or abs(slope(v))*span>TOL
                       for v in (parts[first].C2,parts[last].C1))):
            angles.update({'inlet.C2':parts[first].C2,'outlet.C1':parts[last].C1})
            conflicts['C'] = Conflict('Проверьте углы стыков и прямые торцы отвода.',angles)
        else:
            # A shallow upper cut on a long inlet loses precision when
            # subtracting its two large Z coordinates. Use the lowest
            # sector datum, after checking all the independently read angles.
            reference = min(middle,key=lambda r:measured[r].shift)
            actual['C'] = min(180.,parts[reference].C2*2*(count+1))
            t = slope(actual['C']/(2*(count+1)))
            radii = {r:parts[r].H/(2*t)-parts[r].A/2 for r in middle}
            R = radii[middle[0]]
            if (not all(map(math.isfinite,radii.values())) or max(radii.values())-min(radii.values())>TOL or
                    any(not _clears_axis(R,p) for p in parts.values())):
                conflicts['R'] = Conflict('Проверьте радиус отвода и высоты секторов.',radii)
            else:
                actual['R'] = R
                for k,r in (('L1',first),('L2',last)):
                    value = parts[r].H-(R+parts[r].A/2)*t
                    if value < -TOL:
                        conflicts[k] = Conflict(f'Прямой участок {k} получился отрицательным.',{r:value})
                    else:
                        actual[k] = max(0.,value)
        if conflicts:
            raise DimensionConflict(actual,conflicts)

        layout = self.plan_change(actual,measured)
        for item in layout.members:
            m = measured[item.role]
            p = self.pipe.prepare(dict(item.inputs)).geometry
            target = {k:self.pipe.dimension(p,k,m.basis) for k in self.pipe.dimensions}
            if not self.pipe.matches(m,self.pipe.prepare(dict(target,basis=m.basis))):
                raise KitError('INCONSISTENT','Размеры звена не подтверждены расчётом.',item.role)
        return actual
