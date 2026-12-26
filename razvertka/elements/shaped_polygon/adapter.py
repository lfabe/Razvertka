"""ID 232, nominal outer polygon by incircle or circumcircle."""
from ..shaped import SectionPipe
from .geometry import Polygon, apothem, count


class PolygonPipe(SectionPipe):
    key = 'shaped.polygon'
    title = 'Многоугольный'
    dimensions = ('R','n','H','Rv','s','L','P','C1','C2')
    bases = ('inscribed','circumscribed')

    @staticmethod
    def geometry(values, basis):
        values = dict(values)
        radius = apothem(values['n'], values.pop('R'), basis)
        return Polygon(Rm=radius, **values)

    def prepare(self, inputs):
        from dataclasses import replace
        p = super().prepare(inputs)
        return replace(p, input=dict(p.input, n=count(p.input['n'])))

    @staticmethod
    def dimension(p, name, basis):
        if name=='R':
            return p.Rm if basis=='inscribed' else p.Rb
        return getattr(p, name)

    def form(self, measurement=None):
        from .form import PolygonForm
        return PolygonForm(self, measurement)

    def measure(self, context, tree, record):
        from .reader import measure
        return measure(tree, record)
