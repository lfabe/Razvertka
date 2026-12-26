"""Switch between the inner and outer spans of a profile with a straight seam wall."""
from razvertka.ui.pipe import number
from razvertka.ui.section import SectionControls, draw_section
from .cylinder_01.form import CylinderForm


class SpanForm(CylinderForm):
    angle_fields = {'C1','C2'}
    basis_labels = ('Стороны A и B', 'Наружные', 'Внутренние')
    units = 'Размеры в мм   ·   −90° < C1, C2 < 90°'

    def mount(self, parent, changed):
        controls = SectionControls(parent, self, changed)
        for field in controls.entries:
            field.grid_configure(pady=2)
        return controls

    @staticmethod
    def basis_values(p, inner):
        offset = 2*p.s if inner else 0.
        return dict(A=p.A-offset,B=p.B-offset)

    @classmethod
    def hint(cls, p, inner):
        other = cls.basis_values(p, not inner)
        label = 'Снаружи' if inner else 'Внутри'
        fmt = lambda v: number(round(v,3))
        return (f"{label}   {fmt(other['A'])} × {fmt(other['B'])} мм    ·    "
                f"Длина развёртки ≈ {fmt(p.blank_length)} мм\n"
                f"P от середины стенки, «+» вверх    {p.placement_limits}")

    @staticmethod
    def draw(canvas, p, inner):
        draw_section(canvas,p,inner,-p.A/2,p.A/2,-p.B/2,p.B/2)
