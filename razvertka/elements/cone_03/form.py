"""Outside elevations and plan view of the angled end."""
import math

from razvertka.ui.pipe import PipeControls, PipeForm, number
from .geometry import ObliqueCone


class Cone3Form(PipeForm):
    defaults = ObliqueCone
    fields = (("diameter", "Диаметр основания", "D"), ("low", "Малая высота", "H1"),
              ("high", "Большая высота", "H2"), ("angle", "Угол конуса, °", "A"),
              ("seam", "Положение шва, °", "B"), ("thickness", "Толщина листа", "s"),
              ("lap", "Нахлёст", "L"))
    basis_labels = ("Диаметр D", "Наружный", "Внутренний")
    units = "Высоты по наружной стенке, мм"

    def __init__(self, element, measurement=None):
        super().__init__(element, measurement)
        self.element = element

    def mount(self, parent, changed):
        return Controls(parent, self, changed)

    def profile(self):
        return self.element.prepare(self.inputs).geometry if self.complete else None

    def parse(self, fields, *, inner):
        values = {field[2]: val for field, val in zip(self.fields, fields)}
        return self.element.prepare(dict(values, basis="inner" if inner else "outer")).geometry

    @staticmethod
    def hint(p, inner):
        ends = [number(round(p.end(i)[2], 3)) for i in (0, 1)]
        angle = number(round(math.degrees(math.atan(p.slope)), 3))
        return f"Наклон среза {angle}°    ·    Высоты кромок шва {ends[0]} и {ends[1]} мм"

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 100:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        scale = min((w-106)/p.diameter, (h-134)/p.high)
        cx, y = w/2, h-108
        r = p.diameter*scale/2
        left, right = cx-r, cx+r
        low, high = y-p.low*scale, y-p.high*scale
        x1, x2 = cx-p.radius(p.low)*scale, cx+p.radius(p.high)*scale
        canvas.create_polygon(x1, low, x2, high, right, y, left, y,
                              fill="#deedf8", outline=ink, width=2)
        canvas.create_text(cx, (y+low)/2, text="A", fill=ink)
        for x, edge, end, label in [(left-14, x1, low, "H1"), (right+14, x2, high, "H2")]:
            canvas.create_line(x, y, x, end, arrow="both", fill=ink)
            canvas.create_line(x, end, edge, end, fill=guide, dash=(3, 3))
            canvas.create_text(x + (15 if x > cx else -15), (y+end)/2, text=label, fill=ink)
        draw_base(canvas, p, inner, scale, cx, y, h, ink, guide, seam)


def draw_base(canvas, p, inner, scale, cx, y, h, ink, guide, seam):
    r = p.diameter*scale/2
    rd = r - (scale*p.step if inner else 0)
    canvas.create_line(cx-rd, y+12, cx+rd, y+12, arrow="both", fill=ink)
    canvas.create_text(cx, y+22, text="D", fill=ink)
    b = math.radians(p.seam)
    z = p.end(0)[2]
    canvas.create_line(cx+p.radius(z)*scale*math.cos(b), y-z*scale, cx+r*math.cos(b), y,
                       fill=seam, width=2, dash=(4, 2))
    cy, radius = h-39, 32
    canvas.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline=ink, width=2)
    canvas.create_line(cx, cy, cx+radius+6, cy, fill=guide)
    canvas.create_text(cx+radius+23, cy, text="0°", fill=ink)
    canvas.create_line(cx, cy, cx+radius*math.cos(b), cy-radius*math.sin(b),
                       fill=seam, width=2, arrow="last")
    canvas.create_text(cx-radius-12, cy, text="B", fill=seam)


class Controls(PipeControls):
    def switch_basis(self, *_):
        if self.editing and self.params is not None:
            offset = 2*self.params.step if self.inner.get() else 0.
            self.fields["D"].set(number(self.params.diameter-offset))
        self.changed()
