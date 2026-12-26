"""ID 233 with two parallel walls joined by half circles."""
from ..shaped import SectionPipe
from .geometry import FlatOval


class FlatOvalPipe(SectionPipe):
    key = 'shaped.flatoval'
    title = 'Плоскоовальный'
    dimensions = ('A','B','H','s','L','P','C1','C2')

    @staticmethod
    def geometry(values,basis):
        shift = 2*values['s'] if basis=='inner' else 0.
        if min(values['A'],values['B'])<=0.:
            raise ValueError('Введите положительные стороны сечения.')
        return FlatOval(**dict(values,A=values['A']+shift,B=values['B']+shift))

    def form(self,measurement=None):
        from .form import FlatOvalForm
        return FlatOvalForm(self,measurement)

    def measure(self,context,tree,record):
        from .reader import measure
        return measure(tree,record)
