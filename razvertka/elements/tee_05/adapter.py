"""Two separate conical sheets meeting in the drawing's oblique plane."""
import math

from razvertka.composite.inspect import Conflict,DimensionConflict
from razvertka.composite.model import Joint,KitError,Layout,Member
from ..tee_01.geometry import parameters
from ..tee_04.adapter import AXIAL_TITLES,ForkKit,Leg,measured_piece,placement
from .geometry import junction


class Tee5(ForkKit):
    key = 'tee.05'
    title = 'Тройник тип 5'
    titles = AXIAL_TITLES
    seams = {'central':'B1','inclined':'B2'}
    fields = ('Dtr','dtr','Ltr','dp','Lp','Ar','s','L','B1','B2')

    def form(self,measurement=None):
        from .form import AsymForm
        return AsymForm(self,measurement)

    def prepare(self,inputs):
        v = parameters(inputs,self.fields)
        return self._layout(v)

    def _layout(self,v,*,measured=None):
        try:
            cut = junction(v)
        except (ValueError,ArithmeticError) as exc:
            raise KitError('INVALID_INPUT',str(exc)) from exc
        angle,e = math.radians(v['Ar']),math.radians(cut.angle)
        a,c = math.sin(angle),math.cos(angle)
        x = cut.offset
        members = []
        for role,field in self.seams.items():
            if role=='central':
                h,tip,r = v['Ltr'],v['dtr'],cut.central
                c1,c2,u0 = 0.,90.-cut.angle,-x
                u,w,sign = (-1.,0.,0.),(0.,0.,1.),-1.
                origin = (0.,0.,0.)
            else:
                h,tip,r = cut.height,v['dp'],cut.inclined
                c1,c2,u0 = v['Ar'],90.+cut.angle-v['Ar'],x*c
                u,w,sign = (c,0.,a),(-a,0.,c),1.
                origin = tuple(-x*a*k for k in w)
            try:
                if h<=0:
                    raise ValueError('Линия перелома выше свободного торца.')
                data = dict(basis=v['basis'],D=2*r,d=tip,H=h,C1=c1,C2=c2,
                            X=u0,B=v[field],s=v['s'],L=v['L'])
                if measured is not None:
                    data.update(s=measured[role].s,L=measured[role].L)
                if v['basis']=='inner':
                    data['D'] -= 2*v['s']/math.cos(cut.b if role=='central' else cut.p)
                p = Leg().prepare(data).geometry
            except (ValueError,ArithmeticError) as exc:
                msg = str(exc).replace('Lp','Ltr' if role=='central' else 'Lp')
                raise KitError('INVALID_INPUT',f'{self.titles[role]}. {msg}',role) from exc
            pose = placement(p,u,(0.,sign,0.),w,origin)
            members.append(Member(role,Leg.key,data,pose))
        joint = Joint('central','inclined',(x,0.,0.),(math.cos(e),0.,math.sin(e)))
        return Layout(self.key,v,tuple(members),(joint,))

    def recover(self,measured,basis):
        if measured.keys()!=self.seams.keys() or basis not in ('inner','outer'):
            raise KitError('INCOMPLETE','Проверьте части тройника и базу диаметров.')
        pieces = {}
        for role,m in measured.items():
            try:
                pieces[role] = measured_piece(m)
            except (ValueError,ArithmeticError) as exc:
                raise KitError('INCOMPLETE',f'{self.titles[role]}. {exc}',role) from exc
        tr,p = pieces['central'],pieces['inclined']
        a = measured['inclined'].C1
        x = -tr.offset
        base = tr.bottom-2*tr.thickness*math.sin(math.atan(tr.k))*tr.k
        v = dict(basis=basis,Dtr=base,dtr=tr.top,Ltr=tr.height,dp=p.top,
                 Lp=p.height-x*math.sin(math.radians(a)),Ar=a,B1=tr.seam,B2=p.seam)
        if basis=='inner':
            v.update(Dtr=base-2*tr.step,dtr=tr.top-2*tr.step,dp=p.top-2*p.step)
        conflicts = {}
        for k in ('s','L'):
            values = {r:getattr(m,k) for r,m in measured.items()}
            if abs(values['central']-values['inclined'])>.001:
                conflicts[k] = Conflict(f'Проверьте {k} обоих звеньев.',values)
            else:
                v[k] = values['central']
        # A resolvable sheet conflict must not conceal incompatible cuts.
        # The outer intersection follows the central taper even when the
        # two sheets have different gauges. Use each sheet's own lap.
        check = dict(v,basis='outer',Dtr=base,dtr=tr.top,dp=p.top,s=tr.thickness,L=tr.lap)
        for m in self._layout(check,measured=measured).members:
            reading = measured[m.role]
            data = dict(m.inputs)
            if reading.basis=='inner':
                delta = 2*Leg().prepare(data).geometry.step
                data.update(basis='inner',D=data['D']-delta,d=data['d']-delta)
            if not Leg().matches(reading,Leg().prepare(data)):
                raise KitError('INCONSISTENT','Срезы не соответствуют размерам тройника.',m.role)
        if conflicts:
            raise DimensionConflict(v,conflicts)
        return v
