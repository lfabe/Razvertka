"""Two spans determine both semicircle radii."""
from ..section_form import SpanForm
from .geometry import FlatOval


class FlatOvalForm(SpanForm):
    fields = tuple((k,label,k) for k,label in (
        ('A','Между стенками'), ('B','Между вершинами дуг'), ('H','Высота напротив шва'),
        ('s','Толщина листа'), ('L','Нахлёст'),
        ('P','Смещение шва'), ('C1','Верхний срез, °'), ('C2','Нижний срез, °')))

    @staticmethod
    def defaults():
        return FlatOval(A=160.,B=260.,H=300.,s=2.,L=6.,P=0.,C1=15.,C2=10.)
