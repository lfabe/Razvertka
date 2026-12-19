"""Nominal elevation and plan view of the seam."""
import math

from razvertka.elements.cylinder_01.form import CylinderForm
from razvertka.ui.pipe import number
from .geometry import Oblique


class ObliqueForm(CylinderForm):
    defaults = Oblique
    fields = (*CylinderForm.fields, ("angle", "Угол среза, °", "A"),
              ("seam_angle", "Положение шва, °", "B"))
    units = "Размеры в мм, углы в °"

    @staticmethod
    def hint(p, inner):
        h1, h2 = (number(round(x, 3)) for x in p.ends)
        return (CylinderForm.hint(p, inner) + "\n"
                f"Малая высота {number(round(p.low, 3))} мм    ·    Кромки шва {h1} и {h2} мм")

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 100:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        scale = min((w-98)/p.diameter, (h-134)/p.height)
        cx, y = w/2-6, h-108
        r = p.diameter*scale/2
        left, right = cx-r, cx+r
        low, high = y-p.low*scale, y-p.height*scale
        canvas.create_polygon(left, low, right, high, right, y, left, y,
                              fill="#deedf8", outline=ink, width=2)
        canvas.create_line(left, low, right, low, fill=guide, dash=(3, 3))
        canvas.create_text(cx, (low+high)/2-10, text="A", fill=ink)
        for x, end, label in [(left-14, low, "h"), (right+14, high, "H")]:
            canvas.create_line(x, y, x, end, arrow="both", fill=ink)
            canvas.create_text(x + (12 if x > cx else -12), (y+end)/2, text=label, fill=ink)
        rd = r - (scale*p.thickness if inner else 0)
        canvas.create_line(cx-rd, y+12, cx+rd, y+12, arrow="both", fill=ink)
        canvas.create_text(cx, y+22, text="D", fill=ink)
        b = math.radians(p.seam_angle)
        x = cx+r*math.cos(b)
        canvas.create_line(x, y-p.ends[0]*scale, x, y, fill=seam, width=2, dash=(4, 2))
        cy, radius = h-39, 32
        canvas.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline=ink, width=2)
        canvas.create_line(cx, cy, cx+radius+6, cy, fill=guide)
        canvas.create_text(cx+radius+23, cy, text="0°", fill=ink)
        canvas.create_line(cx, cy, cx+radius*math.cos(b), cy-radius*math.sin(b),
                           fill=seam, width=2, arrow="last")
        canvas.create_text(cx-radius-12, cy, text="B", fill=seam)
