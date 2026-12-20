"""Elevation of the two sections and orientation of the seam."""
import math

from razvertka.elements.cylinder_01.form import CylinderForm
from razvertka.ui.pipe import number
from .geometry import Ridge


class RidgeForm(CylinderForm):
    defaults = Ridge
    fields = (*CylinderForm.fields, ("left", "Левый срез, °", "C1"),
              ("right", "Правый срез, °", "C2"), ("seam_angle", "Положение шва, °", "B"))
    units = "Размеры в мм, углы в °"

    @staticmethod
    def hint(p, inner):
        r = p.diameter/2
        left, right, h1, h2 = (number(round(h, 3)) for h in (p.height_at(-r), p.height_at(r), *p.ends))
        return (CylinderForm.hint(p, inner) + "\n"
                f"Слева {left} мм    ·    Справа {right} мм    ·    Кромки шва {h1} и {h2} мм")

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 100:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        scale = min((w-92)/p.diameter, (h-135)/p.height)
        cx, base = w/2-7, h-110
        radius = p.diameter/2
        r, top = radius*scale, base-p.height*scale
        left, right = cx-r, cx+r
        yl = base-p.height_at(-radius)*scale
        yr = base-p.height_at(radius)*scale
        canvas.create_polygon(left, base, left, yl, cx, top, right, yr, right, base,
                              fill="#deedf8", outline=ink, width=2)
        canvas.create_line(left, top, right+18, top, fill=guide, dash=(3, 2))
        canvas.create_line(cx, top, cx, base, fill=guide, dash=(3, 2))
        canvas.create_text(cx-max(20, r/2), top-10, text="C1", fill=ink)
        canvas.create_text(cx+max(20, r/2), top-10, text="C2", fill=ink)
        canvas.create_line(right, base, right+18, base, fill=guide)
        canvas.create_line(right+15, top, right+15, base, arrow="both", fill=ink)
        canvas.create_text(right+28, (base+top)/2, text="H", fill=ink)
        rd = r-(p.thickness*scale if inner else 0)
        canvas.create_line(cx-rd, base+12, cx+rd, base+12, arrow="both", fill=ink)
        canvas.create_text(cx, base+23, text="D", fill=ink)
        b = math.radians(p.seam_angle)
        x = cx+r*math.cos(b)
        canvas.create_line(x, base-p.ends[0]*scale, x, base, fill=seam, width=2, dash=(4, 2))
        cy = h-39
        canvas.create_oval(cx-32, cy-32, cx+32, cy+32, outline=ink, width=2)
        canvas.create_line(cx, cy-32, cx, cy+32, fill=guide, dash=(3, 2))
        canvas.create_line(cx, cy, cx+42, cy, fill=guide)
        canvas.create_text(cx+55, cy, text="0°", fill=ink)
        canvas.create_line(cx, cy, cx+32*math.cos(b), cy-32*math.sin(b),
                           fill=seam, arrow="last", width=2)
        canvas.create_text(cx-48, cy, text="B", fill=seam)
