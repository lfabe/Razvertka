"""ID 231 with exterior or interior side dimensions and an inner corner radius."""
from ..shaped import SectionPipe
from .geometry import Rectangle


class RectangularPipe(SectionPipe):
    key = 'shaped.rect'
    title = 'Прямоугольный'
    dimensions = ('A','B','H','Rv','s','L','P','C1','C2')

    @staticmethod
    def geometry(values,basis):
        shift = 2*values['s'] if basis=='inner' else 0.
        if min(values['A'],values['B'])<=0.:
            raise ValueError('Введите положительные стороны сечения.')
        return Rectangle(**dict(values,A=values['A']+shift,B=values['B']+shift))

    def form(self,measurement=None):
        from .form import RectangularForm
        return RectangularForm(self,measurement)

    def measure(self,context,tree,record):
        from .reader import measure
        return measure(tree,record)
