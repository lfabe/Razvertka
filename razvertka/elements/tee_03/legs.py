"""Two private roles for the main pipe and the branch of a tee."""
from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from ..cylinder_01.adapter import Cylinder, _number
from .geometry import Header, Saddle


class Run(Cylinder):
    key = 'tee.03.run'
    title = 'Труба тройника типа 3'
    member_only = True
    dimensions = (*Cylinder.dimensions,'B','A','C','Z','Q','N')
    shape = Header
    role_types = tree.RUN_TYPES
    zero = 90.

    def build(self,context,params,roles):
        from .model import build
        return build(context,params.geometry,roles)

    def measure(self,context,snapshot,record):
        from .reader import measure
        return measure(snapshot,record,self)

    def form(self,measurement=None):
        raise ValueError('Измените звено в составе тройника.')

    def prepare(self,inputs):
        if type(inputs) is not dict or set(inputs)!={'basis',*self.dimensions}:
            raise ValueError('Задайте размеры трубы и её выреза.')
        basis = inputs['basis']
        v = {k:_number(inputs[k],k) for k in self.dimensions}
        if basis not in ('outer','inner') or v['N'] not in (1,2) or not 0<=v['B']<360:
            raise ValueError('Проверьте базу диаметра, исполнение и угол шва B.')
        d = v['D'] + (2*v['s'] if basis=='inner' else 0.)
        lap = v.pop('L')
        p = self.shape(d,v['H'],v['s'],lap,(v['B']-self.zero)%360,v['A'],v['C'],v['Z'],v['Q'])
        return Prepared(dict(basis=basis,**v),dict(mode='lap',width=lap),dict(kFactor=.5),p)


class Tap(Run):
    key = 'tee.03.tap'
    title = 'Ответвление тройника типа 3'
    shape = Saddle
    role_types = tree.TAP_TYPES
    zero = 0.
