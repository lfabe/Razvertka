"""Dimension entry and live assembly projection. No CAD handles or calls on the Tk thread."""
import math

from razvertka.composite.model import KitError
from razvertka.ui.pipe import number
from razvertka.ui.three_pipes import ThreePipeControls, _fmt, joint_notice, seam_view
from .geometry import _FIELDS, _TITLES
from .reader import with_shift


_DEFAULT = dict(basis='outer', D=200., L1=200., L2=250., L3=850., H=300., s=2., L=6.,
                B1=90., B2=90., B3=90.)
_LABELS = dict(D='Диаметр', s='Толщина стенки', L='Нахлёст', L1='Слева до стыка',
               L2='Справа до стыка', L3='Общая длина', H='Смещение осей',
               B1='Шов слева, °', B2='Шов в центре, °', B3='Шов справа, °')


class DuckForm:
    composite = True
    native_flat = False
    complete = True

    def __init__(self, element, before):
        self.element = element
        self.title = f'{element.group}   /   {element.title}'
        self.key = element.key
        self.editing = before is not None
        self.editable = element.editable_fields(before.origin if before else 'root')
        self.inputs = {k: before.actual.get(k) for k in _DEFAULT} if before else _DEFAULT.copy()
        self.notice = joint_notice(before,_TITLES,_FIELDS)
        self.poses = {k: p.pose for k, p in before.placements.items()} if before else {}
        self.shift = before.measurements['middle'].shift if before else 0.
        self.conflicts = bool(before and before.conflicts)

    def evaluate(self, fields):
        try:
            layout = with_shift(self.element.prepare(fields), self.shift)
        except KitError as exc:
            raise ValueError(str(exc)) from exc
        v = layout.inputs
        mid = math.hypot(v['L3']-v['L1']-v['L2'], v['H'])
        outer = v['D'] + (2*v['s'] if v['basis'] == 'inner' else 0.)
        hint = [f"По оси слева направо    {_fmt(v['L1'])}  /  {_fmt(mid)}  /  {_fmt(v['L2'])} мм",
                f"Наружный Ø {_fmt(outer)} мм    ·    Внутренний Ø {_fmt(outer-2*v['s'])} мм"
                f"    ·    Срез {_fmt(layout.members[0].inputs['A'])}°"]
        if self.conflicts:
            hint.append(f"Для всех звеньев    s = {number(v['s'])} мм    ·    L = {number(v['L'])} мм")
        moved = [_TITLES[m.role].lower() for m in layout.members if m.role in self.poses
                 and self.element.moved(self.poses[m.role], m.pose, layout)]
        if moved:
            hint.append('Переместятся — ' + ', '.join(moved))
        return {k: v[k] for k in self.editable}, '\n'.join(hint), layout

    def mount(self, parent, changed):
        return ThreePipeControls(parent,self,changed,_LABELS,_diagram)


def _diagram(canvas, w, h, layout):
    """Elevation in assembly XY and end views looking down each local Z axis."""
    v = layout.inputs
    ink, guide, seam = '#075f9c', '#7498b1', '#b44b0b'
    r = v['D']/2 + (v['s'] if v['basis'] == 'inner' else 0.)
    length, rise = v['L3'], v['H']
    scale = min((w-90)/length, (h-202)/(rise+2*r))
    x0 = (w-length*scale)/2-6
    y0 = (h-134+rise*scale)/2
    t = math.tan(math.radians(layout.members[0].inputs['A']))

    def rail(offset):
        # Intersection with both mitre planes at a fixed radial offset.
        return [(x0+x*scale, y0-(y+offset)*scale) for x,y in
                ((0, 0), (v['L1']-offset*t, 0),
                 (length-v['L2']-offset*t, rise), (length, rise))]

    def text(x, y, label, color=ink):
        canvas.create_text(x, y, text=label, fill=color, font=('Segoe UI', 9, 'bold'))

    def dim(a, b, label, dx, dy):
        canvas.create_line(*a, *b, fill=ink, arrow='both', arrowshape=(5, 6, 2))
        text((a[0]+b[0])/2+dx, (a[1]+b[1])/2+dy, label)

    top, base, axis = rail(r), rail(-r), rail(0)
    for i, member in enumerate(layout.members):
        canvas.create_polygon(top[i], top[i+1], base[i+1], base[i],
                              fill='#c6e3f3' if i == 1 else '#dcedf7', outline=ink, width=2)
        angle = math.radians(member.inputs['B'])
        offset = r*math.cos(angle)*(-1 if i < 2 else 1)
        front = member.pose.y[2]*math.sin(angle)
        a, b = rail(offset)[i:i+2]
        canvas.create_line(*a, *b, fill=seam, width=2, dash=(5, 3) if front < -1e-8 else ())
        seam_view(canvas,w,h,i,member)
    canvas.create_line(axis, dash=(6, 3, 1, 3), fill=guide)
    x1, y1 = axis[-1]
    dim((x0, top[-1][1]-15), (x1, top[-1][1]-15), 'L3', 0, -10)
    rd = v['D']*scale/2
    dim((x0-17, y0-rd), (x0-17, y0+rd), 'D', -13, 0)
    dim((x1+17, y0), (x1+17, y1), 'H', 13, 0)
    dim((x0, base[0][1]+13), (axis[1][0], base[0][1]+13), 'L1', 0, 10)
    dim((axis[2][0], base[-1][1]+13), (x1, base[-1][1]+13), 'L2', 0, 10)
    canvas.create_line(15, h-126, w-15, h-126, fill='#cbdfe9')
    text(w/2, h-109, 'Швы   ·   вид вдоль оси с локальной стороны +Z', seam)
