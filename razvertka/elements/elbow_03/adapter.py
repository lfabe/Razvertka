"""Even-sided polygonal elbow. R0 in the assembly is R on the straight pipe."""
from razvertka.composite.model import KitError
from razvertka.composite.section_elbow import SectionElbow
from ..shaped_polygon.adapter import PolygonPipe
from ..shaped_polygon.geometry import count


class PolygonElbow(SectionElbow):
    key = 'elbow.03'
    title = 'Отвод составной тип 3'
    pipe = PolygonPipe()
    dimensions = ('R0','n','Rv','s','L','R','C','L1','L2')

    @staticmethod
    def assembly_field(key):
        return 'R0' if key=='R' else key

    def _inputs(self,inputs):
        v = super()._inputs(inputs)
        try:
            v['n'] = count(v['n'])
        except ValueError as exc:
            raise KitError('INVALID_INPUT',str(exc)) from exc
        return v

    def form(self,measurement=None):
        from .form import PolygonElbowForm
        return PolygonElbowForm(self,measurement)
