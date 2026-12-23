"""Offset cone in elevation and plan."""
import math

from razvertka.ui.pipe import PipeControls, number
from ..cone_03.form import Cone3Form
from .geometry import EccentricCone


class Cone5Form(Cone3Form):
    defaults = EccentricCone
    fields = (("bottom", "Диаметр основания", "D"), ("top", "Диаметр верха", "d"),
              ("height", "Высота", "H"), ("offset", "Смещение осей", "X"),
              ("seam", "Положение шва, °", "B"), ("thickness", "Толщина листа", "s"),
              ("lap", "Нахлёст", "L"))
    basis_labels = ("Диаметры", "Наружные", "Внутренние")
    units = "Размеры в мм по осевому сечению"

    def mount(self, parent, changed):
        return PipeControls(parent, self, changed)

    @staticmethod
    def hint(p, inner):
        length = number(round(p.generator(p.b), 3))
        return f"Образующая шва {length} мм    ·    B от +X против часовой стрелки"

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w < 145 or h < 175:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        left = min(-p.bottom/2, p.offset-p.top/2)
        right = max(p.bottom/2, p.offset+p.top/2)
        scale = min((w-84)/(right-left), (h-162)/p.height)
        x = (w-(left+right)*scale)/2
        u = x+p.offset*scale
        y = h-104
        t = y-p.height*scale
        r, a = scale*p.bottom/2, scale*p.top/2
        canvas.create_polygon(x-r, y, u-a, t, u+a, t, x+r, y, fill="#deedf8", outline=ink, width=2)
        canvas.create_line(x, y+4, x, t-38, fill=guide, dash=(3, 3))
        canvas.create_line(u, t+5, u, t-38, fill=guide, dash=(3, 3))
        if abs(x-u) > 5:
            canvas.create_line(x, t-32, u, t-32, fill=ink, arrow="both")
        canvas.create_text((x+u)/2, t-45, text="X", fill=ink)
        inset = p.step*scale if inner else 0
        for cx, cy, radius, label in [(x, y+13, r, "D"), (u, t-12, a, "d")]:
            canvas.create_line(cx-radius+inset, cy, cx+radius-inset, cy, fill=ink, arrow="both")
            canvas.create_text(cx, cy, text=label, fill=ink, anchor="n" if label == "D" else "s")
        edge = max(x+r, u+a)+15
        canvas.create_line(edge, t, edge, y, fill=ink, arrow="both")
        canvas.create_text(edge+12, (t+y)/2, text="H", fill=ink)
        c = math.cos(p.b)
        canvas.create_line(x+r*c, y, u+a*c, t, fill=seam, dash=(5, 3), width=2)
        x, y = w/2, h-37
        canvas.create_oval(x-29, y-29, x+29, y+29, outline=ink)
        canvas.create_line(x, y, x+37, y, fill=guide)
        canvas.create_text(x+51, y, text="+X", fill=ink)
        canvas.create_line(x, y, x+29*c, y-29*math.sin(p.b), fill=seam, arrow="last", width=2)
        canvas.create_text(x-42, y, text="B", fill=seam)
