"""Side view in the frame of the lower end and a separate seam dial."""
import math

from razvertka.ui.pipe import PipeControls, number
from ..cone_03.form import Cone3Form
from .geometry import TiltedCone


class Cone6Form(Cone3Form):
    defaults = TiltedCone
    fields = (("bottom", "Большой диаметр", "D"), ("top", "Малый диаметр", "d"),
              ("height", "Высота по вертикали", "H"), ("tilt", "Наклон оси, °", "E"),
              ("opening", "Между торцами, °", "F"), ("seam", "Положение шва, °", "B"),
              ("thickness", "Толщина листа", "s"), ("lap", "Нахлёст", "L"))
    basis_labels = ("Диаметры", "Наружные", "Внутренние")
    units = "D и d поперёк оси, размеры в мм"

    def mount(self, parent, changed):
        return PipeControls(parent, self, changed)

    @staticmethod
    def hint(p, inner):
        length = math.dist(p.boundary(False, 0.), p.boundary(True, 0.))
        return (f"По оси {number(round(p.axial, 3))} мм    ·    "
                f"Образующая шва {number(round(length, 3))} мм    ·    "
                f"Угол конуса {number(round(p.angle, 3))}°")

    @staticmethod
    def draw(canvas, p, inner):
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w,h) < 160:
            return
        ink, guide, seam = "#0063ac", "#8ba9bf", "#b55413"
        e, b = math.radians(p.tilt), math.radians(p.seam)
        c, s = math.cos(e), math.sin(e)

        def side(u, z):
            return c*u-s*z, s*u+c*z

        def rim(top, angle):
            z = p.rim(top, angle-b)
            return side(math.cos(angle)*p.radius(z), z-p.datum)

        ends = [rim(top, a) for top,a in ((False,math.pi),(False,0.),(True,0.),(True,math.pi))]
        centers = [(0.,0.), side(0.,p.axial)]
        points = ends+centers
        x0, x1 = min(x for x,y in points), max(x for x,y in points)
        y0, y1 = min(y for x,y in points), max(y for x,y in points)
        scale = min((w-85)/(x1-x0), (h-123)/(y1-y0))

        def screen(point):
            x,y = point
            return (w-28)/2+scale*(x-(x0+x1)/2), 24+(y1-y)*scale

        canvas.create_polygon(*[v for pt in ends for v in screen(pt)], fill="#deedf8", outline=ink, width=2)
        lo, hi = map(screen, centers)
        canvas.create_line(*lo, *hi, fill=guide, dash=(4,3))
        canvas.create_line(*screen(rim(False,b)), *screen(rim(True,b)), fill=seam, dash=(4,2), width=2)
        for (x,y), text, offset in ((lo,"D",12),(hi,"d",-12)):
            canvas.create_text(x,y+offset,text=text,fill=ink)
        right = screen((x1,0.))[0]+14
        canvas.create_line(right,lo[1],right,hi[1],arrow="both",fill=ink)
        canvas.create_text(right+12,(lo[1]+hi[1])/2,text="H",fill=ink)
        canvas.create_text((lo[0]+hi[0])/2-12,(lo[1]+hi[1])/2,text="E",fill=ink)
        x,y = screen(ends[3])
        canvas.create_text(x-12,y,text="F",fill=ink)
        x,y = w/2,h-37
        canvas.create_oval(x-29,y-29,x+29,y+29,outline=ink)
        canvas.create_line(x,y,x+37,y,fill=guide)
        canvas.create_text(x+52,y,text="0°",fill=ink)
        canvas.create_line(x,y,x+29*math.cos(b),y-29*math.sin(b),fill=seam,arrow="last",width=2)
        canvas.create_text(x-42,y,text="B",fill=seam)
