"""Elevation and end view of the two independently oriented sections."""
import math

from razvertka.elements.cylinder_01.form import CylinderForm
from razvertka.ui.pipe import number
from .geometry import DoubleCut


class DoubleForm(CylinderForm):
    defaults = DoubleCut
    fields = (*CylinderForm.fields, ("angle", "Верхний срез, °", "A1"),
              ("lower_angle", "Нижний срез, °", "A2"),
              ("rotation", "Поворот нижнего, °", "A3"),
              ("seam_angle", "Положение шва, °", "B"))
    units = "Размеры в мм, углы в °"

    @staticmethod
    def hint(p, inner):
        h1, h2 = (number(round(x, 3)) for x in p.ends)
        return (CylinderForm.hint(p, inner) + "\n"
                f"Мин. на наружном диаметре {number(round(p.low, 3))} мм    ·    Кромки шва {h1} и {h2} мм")

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 100:
            return
        ink, guide, lower, seam = "#0063ac", "#8ba9bf", "#08796e", "#b55413"
        scale = min((w-90)/p.diameter, (h-136)/p.height)
        cx, top = w/2-5, 20
        radius = p.diameter/2
        r = radius*scale

        def project(t):
            x, y = radius*math.cos(t), radius*math.sin(t)
            z1, z2 = p.limits(x, y)
            return cx+x*scale, top+(z1-p.margin)*scale, top+(z2-p.margin)*scale

        # Project both halves of the lower ellipse to show the effect of A3.
        front = [project(math.pi*i/60) for i in range(61)]
        back = [project(-math.pi*i/60) for i in range(61)]
        upper = [(x, y) for x, y, _ in (front[0], front[-1])]
        visible = [(x, z) for x, _, z in front]
        canvas.create_polygon(upper+visible[::-1], fill="#deedf8", outline=ink, width=2)
        canvas.create_line([(x, z) for x, _, z in back], fill=lower, dash=(3, 3))
        canvas.create_line(visible, fill=lower, width=2)
        x, y, z = project(math.radians(p.seam_angle))
        canvas.create_line(x, y, x, z, fill=seam, width=2, dash=(4, 2))
        bottom = top+p.height*scale
        canvas.create_text(cx, (upper[0][1]+upper[1][1])/2-10, text="A1", fill=ink)
        canvas.create_text(cx, visible[30][1]+10, text="A2", fill=lower)
        for y in (top, bottom):
            canvas.create_line(cx+r, y, cx+r+20, y, fill=guide, dash=(3, 2))
        canvas.create_line(cx+r+14, top, cx+r+14, bottom, arrow="both", fill=ink)
        canvas.create_text(cx+r+26, (top+bottom)/2, text="H", fill=ink)
        rd = r-(p.thickness*scale if inner else 0)
        canvas.create_line(cx-rd, bottom+20, cx+rd, bottom+20, arrow="both", fill=ink)
        canvas.create_text(cx, bottom+30, text="D", fill=ink)
        cy = h-39
        canvas.create_oval(cx-32, cy-32, cx+32, cy+32, outline=ink, width=2)
        canvas.create_line(cx, cy, cx+40, cy, fill=guide)
        canvas.create_text(cx+55, cy, text="0°", fill=ink)
        for label, angle, color, length, offset in (
                ("A3", p.rotation, lower, 32, -13), ("B", p.seam_angle, seam, 23, 13)):
            t = math.radians(angle)
            canvas.create_line(cx, cy, cx+length*math.cos(t), cy-length*math.sin(t),
                               fill=color, arrow="last", width=2)
            canvas.create_line(cx-90, cy+offset, cx-78, cy+offset, fill=color, width=2)
            canvas.create_text(cx-62, cy+offset, text=label, fill=color)
