"""Dimensions and independent longitudinal offsets for a rectangular elbow."""
from razvertka.composite.section_elbow import seams
from ..elbow_01.form import ElbowForm


class SectionElbowForm(ElbowForm):
    positions = staticmethod(seams)
    new_seam = '0'
    seam_label = 'Смещение, мм'
    change = 'смещение'
    cut = 'C1'

    def section(self, member):
        return self.element.pipe.prepare(dict(member.inputs)).geometry


class RectElbowForm(SectionElbowForm):
    defaults = dict(basis='outer',A=200.,B=160.,Rv=8.,s=2.,L=6.,R=300.,C=90.,
                    L1=100.,L2=150.,m=2,P1=0.,P2=0.,P3=0.,P4=0.)
    labels = dict(A='В плоскости изгиба',B='Поперёк изгиба',Rv='Радиус внутри',
                  s='Толщина листа',L='Нахлёст',R='Радиус по оси',C='Угол поворота, °',
                  L1='Прямой вход',L2='Прямой выход',m='Средних секторов')
    basis_label = 'Размеры A и B'
    bases = (('outer','Наружные'),('inner','Внутренние'))
    units = 'Размеры в мм   ·   Rv внутри сгиба'
    spans = ('A','B')
