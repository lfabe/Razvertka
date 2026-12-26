"""Rectangular cross section, opposite-wall height and independent cuts."""
from ..section_form import SpanForm
from .geometry import Rectangle


class RectangularForm(SpanForm):
    fields = tuple((k,label,k) for k,label in (
        ('A','Ширина'), ('B','Стенка со швом'), ('H','Высота напротив шва'),
        ('Rv','Внутренний радиус'), ('s','Толщина листа'), ('L','Нахлёст'),
        ('P','Смещение шва'), ('C1','Верхний срез, °'), ('C2','Нижний срез, °')))

    @staticmethod
    def defaults():
        return Rectangle(A=200.,B=160.,H=300.,Rv=8.,s=2.,L=6.,P=0.,C1=15.,C2=10.)
