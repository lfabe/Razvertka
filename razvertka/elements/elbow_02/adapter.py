"""Rectangular sheet elbow with a separate linear seam position for each member."""
from razvertka.composite.section_elbow import SectionElbow
from ..shaped_rect.adapter import RectangularPipe


class RectElbow(SectionElbow):
    key = 'elbow.02'
    title = 'Отвод составной тип 2'
    pipe = RectangularPipe()
    dimensions = ('A','B','Rv','s','L','R','C','L1','L2')

    def form(self, measurement=None):
        from .form import RectElbowForm
        return RectElbowForm(self,measurement)
