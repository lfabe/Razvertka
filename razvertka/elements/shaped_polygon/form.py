"""Cross section dimensioned by its incircle or theoretical circumcircle."""
import math

from razvertka.ui.pipe import number
from razvertka.ui.section import SectionControls, draw_section
from ..cylinder_01.form import CylinderForm
from .adapter import PolygonPipe
from .geometry import Polygon


class PolygonForm(CylinderForm):
    bases = PolygonPipe.bases
    fields = (('Rm','Радиус','R'), ('n','Число граней','n'),
              ('H','Высота напротив шва','H'), ('Rv','Внутренний радиус','Rv'),
              ('s','Толщина листа','s'), ('L','Нахлёст','L'), ('P','Смещение шва','P'),
              ('C1','Верхний срез, °','C1'), ('C2','Нижний срез, °','C2'))
    counts = ('n',)
    angle_fields = {'C1','C2'}
    basis_labels = ('Радиус', 'Вписанный Rm', 'Описанный Rb')
    units = 'Размеры в мм   ·   n чётное, 4–64'

    @staticmethod
    def defaults():
        return Polygon(Rm=100., n=6, H=300., Rv=8., s=2., L=6., P=0., C1=15., C2=10.)

    def mount(self, parent, changed):
        controls = SectionControls(parent, self, changed)
        # A converted radius can have 15 significant digits plus a separator.
        for field in controls.entries:
            field.configure(width=18)
            field.grid_configure(pady=2)
        return controls

    @staticmethod
    def basis_values(p, inner):
        return dict(R=p.Rb if inner else p.Rm)

    @staticmethod
    def hint(p, inner):
        low, high = p.range_p
        fmt = lambda v: number(round(v,3))
        other = 'Rm = '+fmt(p.Rm) if inner else 'Rb = '+fmt(p.Rb)
        return (f"{other} мм    ·    Длина развёртки ≈ {fmt(p.blank_length)} мм\n"
                f"P от середины грани, «+» вверх по схеме    {fmt(low)} < P < {fmt(high)} мм")

    @staticmethod
    def draw(canvas, p, inner):
        radius = ('Rb',p.Rm,p.Rm*math.tan(math.pi/p.n)) if inner else ('Rm',p.Rm,0.)
        draw_section(canvas,p,False,-p.Rm,p.Rm,-p.B/2,p.B/2,radius=radius)
