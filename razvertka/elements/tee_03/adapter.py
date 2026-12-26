"""An eccentric cylindrical branch seated on or inserted into a round header."""
import math

from razvertka.composite.inspect import Conflict,DimensionConflict
from razvertka.composite.model import Joint,KitError,Layout,Member,Pose
from razvertka.composite.round_members import RoundKit,outer
from ..cylinder_01.reader import TOL
from ..tee_01.geometry import parameters
from .legs import Run,Tap


SEAMS = {'run':'B1','tap':'B2'}
TITLES = {'run':'Труба','tap':'Ответвление'}


def require(ok,message):
    if not ok:
        raise KitError('INVALID_INPUT',message)


class Tee3(RoundKit):
    key = 'tee.03'
    title = 'Тройник тип 3'
    group = 'Тройники'
    algorithm = 1
    fields = ('N','D','d','s','L','A','C','L1','L2','L3','L4','L5','B1','B2')

    def form(self,measurement=None):
        from .form import BranchForm
        return BranchForm(self,measurement)

    def suffixes(self,inputs=None):
        return {k:v.lower() for k,v in TITLES.items()}

    def editable_fields(self,role,inputs=None):
        if role=='root':
            return ('basis',*self.fields)
        if role not in SEAMS:
            raise KitError('UNVERIFIED_LINK','Неизвестная часть тройника.',role)
        return (SEAMS[role],)

    def prepare(self,inputs):
        v = parameters(inputs,self.fields)
        require(v['N'] in (1,2),'Укажите исполнение 1 или 2.')
        v['N'] = int(v['N'])
        inset = v['N']==1
        require(min(v[k] for k in ('d','L1','L2','L3'))>0 and v['L2']<v['L1'],
                'Нужны положительные размеры и 0 < L2 < L1.')
        require(min(v['L4'],v['L5'])>=0 and (inset or v['L4']==v['L5']==0.),
                'L4 и L5 допустимы только для исполнения 1 и не могут быть отрицательными.')
        require(0<v['A']<=90.,'Задайте угол 0° < A ≤ 90°.')
        a = math.sin(math.radians(v['A']))
        b = math.cos(math.radians(v['A'])) if v['A']!=90. else 0.
        s = v['s']
        adjust = s if v['basis']=='inner' else 0.
        radius,r = v['D']/2+adjust,v['d']/2+adjust
        q = r+v['L4']+s*b/2 if inset else r-s-s*b/2
        if inset:
            require(q>=r+s-1e-9,f'Полка нахлёста не проходит. Увеличьте L4 до {s*(1-b/2):.6g} мм или более.')
        common = {k:v[k] for k in ('basis','s','L','N','A','C')}
        run = dict(common,D=v['D'],H=v['L1'],B=v['B1'],Z=v['L2'],Q=q)
        tap = dict(common,D=v['d'],H=v['L3']/a,B=v['B2'],Z=v['L3']/a+v['L5'],
                   Q=radius-(s if inset else 0.))
        try:
            pipe = Run().prepare(run).geometry
            saddle = Tap().prepare(tap).geometry
            pipe.clear_seam(saddle.outline)
            if inset:
                require(saddle.clears(radius,v['L3']),
                        'Свободный торец не выходит за трубу. Увеличьте L3.')
        except (ValueError,ArithmeticError) as exc:
            raise KitError('INVALID_INPUT',str(exc)) from exc
        start = (v['L2']+v['L3']*b/a,v['C'],v['L3'])
        require(all(map(math.isfinite,start)),'Проверьте длину и наклон ответвления.')
        first = Pose((0.,0.,0.),(0.,0.,1.),(0.,-1.,0.),(1.,0.,0.))
        second = Pose(start,(a,0.,-b),(0.,-1.,0.),(-b,0.,-a))
        members = Member('run',Run.key,run,first),Member('tap',Tap.key,tap,second)
        joint = Joint('run','tap',(v['L2'],v['C'],0.),(b,0.,a))
        return Layout(self.key,v,members,(joint,))

    def plan_change(self,inputs,measurements):
        return self.prepare(inputs)

    def recover(self,measured,basis):
        if measured.keys()!=SEAMS.keys() or basis not in ('inner','outer'):
            raise KitError('INCOMPLETE','Проверьте состав тройника и базу диаметров.')
        for role,m in measured.items():
            if (not m.complete or m.basis not in ('inner','outer') or m.unfolded
                    or any(type(getattr(m,k,None)) not in (int,float) or not math.isfinite(getattr(m,k))
                           for k in Run.dimensions)):
                raise KitError('INCOMPLETE',f'{TITLES[role]}. Проверьте срез и состояние детали.',role)
        run,tap = measured['run'],measured['tap']
        v = dict(basis=basis,L1=run.H,L2=run.Z,B1=run.B,B2=tap.B)
        conflicts = {}
        for k in ('A','C','L','s','N'):
            u,w = getattr(run,k),getattr(tap,k)
            if abs(u-w)>TOL:
                conflicts[k] = Conflict(f'Не совпадает {k}.',dict(run=u,tap=w))
            else:
                v[k] = u
        def display(m):
            return outer(m)-(2*m.s if basis=='inner' else 0.)
        v.update(D=display(run),d=display(tap),L3=tap.H*math.sin(math.radians(tap.A)))
        if v.get('N')==1:
            b = math.cos(math.radians(run.A)) if run.A!=90. else 0.
            v.update(L4=run.Q-outer(tap)/2-run.s*b/2,L5=tap.Z-tap.H)
            if abs(v['L5'])<1e-9:
                v['L5'] = 0.
        elif v.get('N')==2:
            v.update(L4=0.,L5=0.)
        if conflicts:
            raise DimensionConflict(v,conflicts)
        t = self.prepare(v)
        for member,element in zip(t.members,(Run(),Tap())):
            m = measured[member.role]
            data = dict(member.inputs,basis=m.basis,D=m.D)
            if not element.matches(m,element.prepare(data)):
                raise KitError('INCONSISTENT','Размер выреза не соответствует сопряжённой детали.',member.role)
        return v
