"""Global elevation and normal section of the inclined pipe."""
import math

from razvertka.elements.cylinder_01.form import CylinderForm
from razvertka.ui.pipe import number
from .geometry import Inclined


class InclinedForm(CylinderForm):
    defaults = Inclined
    fields = (CylinderForm.fields[0], ("height", "Высота по вертикали", "H"),
              *CylinderForm.fields[2:], ("inclination", "Ось к горизонтали, °", "A"),
              ("upper", "Верхний срез, °", "C1"), ("lower", "Нижний срез, °", "C2"),
              ("seam_angle", "Положение шва, °", "B"))
    units = "Размеры в мм, углы в °"

    @staticmethod
    def hint(p, inner):
        offset, length = (number(round(x, 3)) for x in (p.offset, p.axis_length))
        return (CylinderForm.hint(p, inner) + "\n"
                f"Смещение центров {offset} мм    ·    Длина по оси {length} мм")

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 125:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        radius = p.diameter/2

        def end(u, i):
            x, _, z = p.world(u, 0., p.limits(u)[i])
            return x, z

        corners = [end(u, i) for u, i in ((-radius, 0), (-radius, 1), (radius, 1), (radius, 0))]
        xs, zs = zip(*corners)
        scale = min((w-95)/(max(xs)-min(xs)), (h-124)/(max(zs)-min(zs)))
        cx, cy = w/2-15, (h-80)/2

        def project(x, z):
            return cx+scale*(x-(max(xs)+min(xs))/2), cy-scale*(z-(max(zs)+min(zs))/2)

        canvas.create_polygon([project(*pt) for pt in corners], fill="#deedf8", outline=ink, width=2)
        bottom, top = [project(*end(0., i)) for i in (0, 1)]
        canvas.create_line(bottom, top, fill=guide, dash=(8, 3, 2, 3))
        canvas.create_line(bottom, (bottom[0]+38, bottom[1]), fill=guide, dash=(3, 2))
        angle = math.radians(p.inclination)/2
        canvas.create_text(bottom[0]+26*math.cos(angle), bottom[1]-26*math.sin(angle), text="A", fill=ink)
        dim = cx+(max(xs)-min(xs))*scale/2+20
        for (x, y), label, dy in ((top, "C1", -12), (bottom, "C2", 12)):
            canvas.create_line(x, y, dim+4, y, fill=guide, dash=(3, 2))
            canvas.create_text(x, y+dy, text=label, fill=ink)
        canvas.create_line(dim, top[1], dim, bottom[1], arrow="both", fill=ink)
        canvas.create_text(dim+14, (top[1]+bottom[1])/2, text="H", fill=ink)
        b = math.radians(p.seam_angle)
        u = radius*math.cos(b)
        canvas.create_line([project(*end(u, i)) for i in (0, 1)], fill=seam, width=2, dash=(4, 2))
        cy = h-40
        canvas.create_oval(cx-32, cy-32, cx+32, cy+32, outline=ink, width=2)
        canvas.create_line(cx, cy, cx+40, cy, fill=guide)
        canvas.create_text(cx+55, cy, text="0°", fill=ink)
        canvas.create_line(cx, cy, cx+32*math.cos(b), cy-32*math.sin(b), fill=seam, arrow="last", width=2)
        canvas.create_text(cx+55, cy-18, text="B", fill=seam)
        rd = 32*(1-p.thickness/radius if inner else 1.)
        for y in (cy-rd, cy+rd):
            canvas.create_line(cx-54, y, cx, y, fill=guide, dash=(3, 2))
        canvas.create_line(cx-50, cy-rd, cx-50, cy+rd, arrow="both", fill=ink)
        canvas.create_text(cx-63, cy, text="D", fill=ink)
