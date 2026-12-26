"""Rectangular cross section, opposite-wall height and independent cuts."""
from razvertka.ui.pipe import number
from razvertka.ui.section import SectionControls, draw_section
from ..cylinder_01.form import CylinderForm
from .geometry import Rectangle


class RectangularForm(CylinderForm):
    fields = tuple((k,label,k) for k,label in (
        ('A','Ширина'), ('B','Стенка со швом'), ('H','Высота напротив шва'),
        ('Rv','Внутренний радиус'), ('s','Толщина листа'), ('L','Нахлёст'),
        ('P','Смещение шва'), ('C1','Верхний срез, °'), ('C2','Нижний срез, °')))
    angle_fields = {'C1','C2'}
    basis_labels = ('Стороны A и B', 'Наружные', 'Внутренние')
    units = 'Размеры в мм   ·   −90° < C1, C2 < 90°'

    @staticmethod
    def defaults():
        return Rectangle(A=200.,B=160.,H=300.,Rv=8.,s=2.,L=6.,P=0.,C1=15.,C2=10.)

    def mount(self, parent, changed):
        return SectionControls(parent, self, changed)

    @staticmethod
    def basis_values(p, inner):
        offset = 2*p.s if inner else 0.
        return dict(A=p.A-offset,B=p.B-offset)

    @classmethod
    def hint(cls, p, inner):
        other = cls.basis_values(p, not inner)
        label = 'Снаружи' if inner else 'Внутри'
        fmt = lambda v: number(round(v,3))
        low, high = p.range_p
        return (f"{label}   {fmt(other['A'])} × {fmt(other['B'])} мм    ·    "
                f"Длина развёртки ≈ {fmt(p.blank_length)} мм\n"
                f"P от середины стенки B, «+» вверх по схеме    {fmt(low)} < P < {fmt(high)} мм")

    @staticmethod
    def draw(canvas, p, inner):
        draw_section(canvas,p,inner,-p.A/2,p.A/2,-p.B/2,p.B/2)
