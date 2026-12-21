"""Axial elevation and seam angle of the two-plane cone."""
import math

from razvertka.ui.pipe import number
from ..cone_03.form import Cone3Form, draw_base
from .geometry import RidgeCone


class Cone4Form(Cone3Form):
    defaults = RidgeCone
    fields = (("diameter", "Диаметр основания", "D"), ("height", "Высота до стыка", "H"),
              ("angle", "Угол конуса, °", "A"), ("left", "Левый срез, °", "C1"),
              ("right", "Правый срез, °", "C2"), ("seam", "Положение шва, °", "B"),
              ("thickness", "Толщина листа", "s"), ("lap", "Нахлёст", "L"))
    units = "Размеры в мм, срезы от горизонтали"

    @staticmethod
    def hint(p, inner):
        h = [number(round(p.end(i)[2], 3)) for i in (0, 1)]
        return f"Высоты кромок шва {h[0]} и {h[1]} мм"

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 145:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        scale = min((w-106)/p.diameter, (h-148)/p.height)
        cx, y = w/2, h-108
        r = p.diameter*scale/2
        b = math.radians(p.seam)
        top = y-p.height*scale
        zl, zr = p.rim_height(math.pi-b), p.rim_height(-b)
        x1, x2 = cx-p.radius(zl)*scale, cx+p.radius(zr)*scale
        y1, y2 = y-zl*scale, y-zr*scale
        canvas.create_polygon(cx-r, y, x1, y1, cx, top, x2, y2, cx+r, y,
                              fill="#deedf8", outline=ink, width=2)
        canvas.create_line(cx-r, top, cx+r+18, top, fill=guide, dash=(3, 3))
        canvas.create_line(cx+r+18, top, cx+r+18, y, arrow="both", fill=ink)
        canvas.create_text(cx+r+32, (y+top)/2, text="H", fill=ink)
        canvas.create_text(cx, (y+top)/2, text="A", fill=ink)
        for x, tag in [(x1, "C1"), (x2, "C2")]:
            canvas.create_text((x+cx)/2 + (-10 if x<cx else 10), top-12, text=tag, fill=ink)
        draw_base(canvas, p, inner, scale, cx, y, h, ink, guide, seam)
