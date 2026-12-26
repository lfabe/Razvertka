"""Two independently seamed members of the symmetric fork."""
from dataclasses import replace
import math

from razvertka.catalog import Prepared
from razvertka.kompas_v24.tree import TILTED_CONE_TYPES
from razvertka.composite.inspect import Conflict,DimensionConflict
from razvertka.composite.model import Joint,KitError,Layout,Member,Pose
from razvertka.composite.round_members import RoundKit
from ..cone_03.adapter import SectionAdapter
from ..tee_01.geometry import parameters
from .geometry import ForkPiece,taper


SEAMS = {'left':'B1','right':'B2'}
TITLES = {'left':'Левое звено','right':'Правое звено'}
AXIAL_TITLES = {'central':'Центральный патрубок','inclined':'Наклонный патрубок'}


class Leg(SectionAdapter):
    key = 'tee.04.leg'
    member_only = True
    member_titles = {**TITLES,**AXIAL_TITLES}
    role_types = TILTED_CONE_TYPES
    title = 'Коническое звено тройника'
    dimensions = ('D','d','H','C1','C2','X','B','s','L')

    def prepare(self,inputs):
        try:
            v = parameters(inputs,self.dimensions)
        except KitError as exc:
            raise ValueError(str(exc)) from exc
        if not v['H']>0 or not v['D']>v['d']>0:
            raise ValueError('Проверьте диаметры и осевую длину звена.')
        k = (v['D']-v['d'])/(2*v['H'])
        delta = 2*v['s']*math.hypot(1.,k) if v['basis']=='inner' else 0.
        width = v.pop('L')
        p = ForkPiece(v['D']+delta,v['d']+delta,v['H'],v['C1'],v['C1']+v['C2'],
                      v['B'],v['s'],width,offset=v['X'])
        return Prepared(v,dict(mode='lap',width=width),dict(kFactor=.5),p)

    def measure(self,context,snapshot,record):
        from .reader import measure
        return measure(context.session.document,snapshot,record)

    def build(self,context,params,roles):
        from ..cone_03.model import build
        from ..cone_06.reader import check_contact,check_flat
        return build(context,params.geometry,roles,two_rims=True,
                     verify_contact=check_contact,verify_flat=check_flat)

    def form(self,measurement=None):
        raise ValueError('Измените звено в составе тройника.')


def placement(p,u,v,w,origin=(0.,0.,0.)):
    """The KOMPAS stock has the seam at local +X. Rotate the occurrence, too."""
    b = math.radians(p.seam)
    c,s = math.cos(b),math.sin(b)
    x = tuple(i*c+j*s for i,j in zip(u,v))
    y = tuple(-i*s+j*c for i,j in zip(u,v))
    return Pose(tuple(a-p.datum*b for a,b in zip(origin,w)),x,y,w)


def measured_piece(m):
    if not m.complete or m.unfolded or any(type(getattr(m,k,None)) not in (int,float) or
            not math.isfinite(getattr(m,k)) for k in (*Leg.dimensions,'shift')):
        raise ValueError('Проверьте размеры и сверните звено.')
    fields = {k:getattr(m,k) for k in Leg.dimensions}
    return Leg().prepare(dict(fields,basis=m.basis)).geometry


class ForkKit(RoundKit):
    group = 'Тройники'
    algorithm = 1
    seam_rotates_member = True

    def suffixes(self,inputs=None):
        return {k:v.lower() for k,v in self.titles.items()}

    def editable_fields(self,role,inputs=None):
        if role=='root':
            return ('basis',*self.fields)
        if role not in self.seams:
            raise KitError('UNVERIFIED_LINK','Неизвестная часть тройника.',role)
        return (self.seams[role],)

    def plan_change(self,inputs,measurements):
        layout = self.prepare(inputs)
        result = []
        for m in layout.members:
            old = measurements[m.role]
            try:
                # Use the same lower and upper allowances as cone_03.model.build.
                # Check both sheets before the first one can be saved.
                original = replace(measured_piece(old),shift=old.shift)
                if type(old.stock) not in (float,int) or not math.isfinite(old.stock):
                    raise ValueError('Не определена длина обечайки.')
                target = Leg().prepare(dict(m.inputs)).geometry
                replace(target,shift=old.shift,extra=old.stock-original.stock)
            except (ValueError,ArithmeticError) as exc:
                raise KitError('INVALID_INPUT',f'{self.titles[m.role]}. {exc}',m.role) from exc
            pose = replace(m.pose,origin=m.pose.point((0.,0.,-old.shift)))
            result.append(replace(m,pose=pose))
        return replace(layout,members=tuple(result))


class Tee4(ForkKit):
    key = 'tee.04'
    title = 'Тройник тип 4'
    titles = TITLES
    seams = SEAMS
    fields = ('D','d','Lp','Ar','s','L','B1','B2')

    def form(self,measurement=None):
        from .form import ForkForm
        return ForkForm(self,measurement)

    def prepare(self,inputs):
        v = parameters(inputs,self.fields)
        if not 0<v['Ar']<90 or v['d']<=0:
            raise KitError('INVALID_INPUT','Укажите 0° < Ar < 90° и положительный d.')
        angle = math.radians(v['Ar'])
        a,b = math.sin(angle),math.cos(angle)
        members = []
        for sign,(role,field) in zip((1,-1),SEAMS.items()):
            try:
                k = taper(v['D']-v['d'],v['Lp'],v['s'])
                data = dict(basis=v['basis'],D=v['d']+2*v['Lp']*k,d=v['d'],H=v['Lp'],
                            C1=v['Ar'],C2=90.-v['Ar'],X=0.,B=v[field],s=v['s'],L=v['L'])
                p = Leg().prepare(data).geometry
            except (ValueError,ArithmeticError) as exc:
                raise KitError('INVALID_INPUT',f'{TITLES[role]}. {exc}',role) from exc
            pose = placement(p,(sign*b,0.,a),(0.,sign,0.),(-sign*a,0.,b))
            members.append(Member(role,Leg.key,data,pose))
        joint = Joint('left','right',(0.,0.,0.),(1.,0.,0.))
        return Layout(self.key,v,tuple(members),(joint,))

    def recover(self,measured,basis):
        if measured.keys()!=SEAMS.keys() or basis not in ('inner','outer'):
            raise KitError('INCOMPLETE','Проверьте звенья и базу диаметров тройника.')
        common = {}
        result = dict(basis=basis)
        for role,field in SEAMS.items():
            m = measured[role]
            try:
                p = measured_piece(m)
                if abs(m.C1+m.C2-90.)>1e-8 or abs(m.X)>.001:
                    raise ValueError('Срезы должны быть перпендикулярны и сходиться на оси.')
            except (ValueError,ArithmeticError) as exc:
                raise KitError('INCOMPLETE',f'{TITLES[role]}. {exc}',role) from exc
            correction = 2*p.step if basis=='inner' else 0.
            offset = p.thickness*math.sin(math.atan(p.k))
            result[field] = p.seam
            actual = dict(D=p.bottom-2*offset*p.k-correction,d=p.top-correction,Lp=p.height,
                          Ar=m.C1,L=p.lap,s=p.thickness)
            for name,value in actual.items():
                common.setdefault(name,{})[role] = value
        conflicts = {}
        for name,values in common.items():
            if abs(values['left']-values['right'])>(1e-8 if name=='Ar' else .001):
                conflicts[name] = Conflict(f'Проверьте {name} обоих звеньев.',values)
            else:
                result[name] = values['left']
        if conflicts:
            raise DimensionConflict(result,conflicts)
        self.prepare(result)
        return result
