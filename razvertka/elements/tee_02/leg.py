"""The internal 252 sheet member is always owned by a kit."""
from razvertka.catalog import Prepared
from ..cylinder_01.adapter import Cylinder, _number
from ..cylinder_03.adapter import DoubleCylinder
from .geometry import Corner


class CornerCylinder(DoubleCylinder):
    key = 'tee.02.leg'
    title = 'Звено тройника типа 2'
    member_only = True
    dimensions = (*Cylinder.dimensions, 'B')

    def form(self, measurement=None):
        raise ValueError('Откройте звено в составе тройника.')

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {'basis',*self.dimensions}:
            raise ValueError('Укажите размеры звена тройника и угол шва.')
        basis = inputs['basis']
        if basis not in ('inner','outer'):
            raise ValueError('Укажите базу диаметра.')
        values = {key:_number(inputs[key],key) for key in self.dimensions}
        d = values['D'] + (2*values['s'] if basis=='inner' else 0)
        lap = values.pop('L')
        geometry = Corner(d,values['H'],values['s'],lap,values['B'])
        return Prepared(dict(basis=basis,**values),dict(mode='lap',width=lap),
                        dict(kFactor=.5),geometry)

    def measure(self, context, tree, record):
        from .reader import measure
        return measure(tree,record)

    def build(self, context, params, roles):
        from .model import build
        return build(context,params.geometry,roles)
