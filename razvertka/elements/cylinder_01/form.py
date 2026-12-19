"""Dimensioned elevation for a straight pipe."""
from razvertka.ui.pipe import PipeForm, number
from .geometry import CylinderGeometry


class CylinderForm(PipeForm):
    fields = (("diameter", "Диаметр", "D"), ("height", "Высота", "H"),
              ("thickness", "Толщина листа", "s"), ("lap", "Нахлёст", "L"))
    basis_labels = ("Диаметр", "Наружный", "Внутренний")
    defaults = CylinderGeometry

    def __init__(self, element, measurement):
        self.element = element
        super().__init__(element, measurement)

    def profile(self):
        return self.element.prepare(self.inputs).geometry if self.complete else None

    def parse(self, values, *, inner):
        inputs = {key: value for (_, _, key), value in zip(self.fields, values)}
        inputs["basis"] = "inner" if inner else "outer"
        return self.element.prepare(inputs).geometry

    @staticmethod
    def hint(p, inner):
        label = "Наружный" if inner else "Внутренний"
        diameter = p.diameter if inner else p.diameter - 2 * p.thickness
        length = number(round(p.blank_length, 3))
        return f"{label} диаметр {number(diameter)} мм    ·    Длина развёртки ≈ {length} мм"

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 100:
            return
        scale = min((w-96)/p.diameter, (h-84)/p.height)
        cx, cy = w/2-12, h/2-12
        radius, half = scale*p.diameter/2, scale*p.height/2
        top, bottom = cy-half, cy+half
        left, right = cx-radius, cx+radius
        s = scale*p.thickness
        guide, ink = "#8ba9bf", "#0063ac"
        canvas.create_rectangle(left, top, right, bottom, outline="#235578", fill="#deedf8", width=2)
        for x in (left+s, right-s):
            canvas.create_line(x, top, x, bottom, fill=ink if inner else guide, dash=(4, 3))
        canvas.create_line(cx, top-12, cx, bottom+12, fill=guide, dash=(9, 3, 2, 3))
        for y in (top, bottom):
            canvas.create_line(right+3, y, right+28, y, fill=guide)
        r = radius-s if inner else radius
        for x in (cx-r, cx+r):
            canvas.create_line(x, bottom+3, x, bottom+29, fill=guide)
        canvas.create_line(cx-r, bottom+23, cx+r, bottom+23, arrow="both", fill=ink)
        canvas.create_line(right+22, top, right+22, bottom, arrow="both", fill=ink)
        for symbol, x, y in (("D", cx, bottom+36), ("H", right+36, cy)):
            canvas.create_text(x, y, text=symbol, fill=ink, font=("Segoe UI", 10, "bold"))
