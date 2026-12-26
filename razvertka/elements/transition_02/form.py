"""Dimension entry and live assembly projection. No CAD handles or calls on the Tk thread."""
import math

from razvertka.composite.model import KitError
from razvertka.ui.pipe import number
from .geometry import _FIELDS, _TITLES
from .reader import with_shift


_DEFAULT = dict(basis='outer', D=200., L1=200., L2=250., L3=850., H=300., s=2., L=6.,
                B1=90., B2=90., B3=90.)
_LABELS = dict(D='Диаметр', s='Толщина стенки', L='Нахлёст', L1='Слева до стыка',
               L2='Справа до стыка', L3='Общая длина', H='Смещение осей',
               B1='Шов слева, °', B2='Шов в центре, °', B3='Шов справа, °')


def _fmt(value):
    return number(round(value, 3))


def _notice(before):
    if before is None:
        return ''
    lines = []
    if before.origin != 'root':
        lines.append(f'{before.files["root"].name}  ·  {_TITLES[before.origin]}. '
                     'Здесь можно изменить только угол своего шва.')
    if before.changes:
        lines.append('Изменено в модели    ' + '    ·    '.join(
            f'{k}   {_fmt(a)} → {_fmt(b)}' for k, (a, b) in before.changes.items()))
    for conflict in before.conflicts.values():
        values = []
        for name, v in conflict.values.items():
            role, _, angle = name.partition('.')
            label = _TITLES[role].split()[0]
            values.append(f'{label} {angle} {_fmt(v)}'.replace('  ', ' '))
        lines.append(conflict.reason + ' ' + '   ·   '.join(values))
    if before.conflicts:
        old = [f'{k} = {number(before.root.inputs[k])}' for k in _FIELDS if k not in before.actual]
        lines.append('В записи    ' + '    ·    '.join(old) + '. Введите общие значения в пустые поля.')
    return '\n'.join(lines)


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
        self.notice = _notice(before)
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
        return DuckControls(parent, self, changed)


class DuckControls:
    def __init__(self, parent, page, changed):
        import tkinter as tk
        from tkinter import ttk

        self.page, self.changed = page, changed
        self.layout = None
        self.traces, self.fields, self.entries = [], {}, {}
        self.basis = tk.StringVar(parent, value=page.inputs['basis'])
        self.previous = self.basis.get()
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        bar = ttk.Frame(parent)
        bar.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 10))
        ttk.Label(bar, text='Диаметр', style='Strong.TLabel').pack(side='left')
        for name, label in (('outer', 'Наружный'), ('inner', 'Внутренний')):
            button = ttk.Radiobutton(bar, text=label, variable=self.basis, value=name)
            button.pack(side='left', padx=(14, 0))
            if 'basis' not in page.editable:
                button.state(['disabled'])
        ttk.Label(bar, text='Размеры в мм   ·   0° ≤ B < 360°', style='Muted.TLabel').pack(side='right')
        self.canvas = tk.Canvas(parent, width=394, height=348, bg='#eff6fb', highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky='nsew', padx=(0, 20))
        self.canvas.bind('<Configure>', self.draw)
        grid = ttk.Frame(parent)
        grid.grid(row=1, column=1, sticky='ns')
        for i, (k, label) in enumerate(_LABELS.items()):
            y = (8 if k in ('L1','B1') else 1, 1)
            grid.rowconfigure(i, weight=1)
            ttk.Label(grid, text=k, style='Symbol.TLabel', width=3).grid(row=i, column=0, pady=y)
            ttk.Label(grid, text=label).grid(row=i, column=1, sticky='w', padx=(3, 13), pady=y)
            var = tk.StringVar(parent, value=number(page.inputs[k]))
            entry = ttk.Entry(grid, textvariable=var, justify='right', width=17, font=('Segoe UI', 11))
            entry.grid(row=i, column=2, ipady=3, pady=y)
            if k not in page.editable:
                entry.state(['readonly'])
            else:
                entry.bind('<FocusIn>', lambda e: e.widget.selection_range(0, 'end'))
                self.traces.append((var, var.trace_add('write', changed)))
            self.fields[k], self.entries[k] = var, entry
        self.traces.append((self.basis, self.basis.trace_add('write', self.switch_basis)))
        editable = [k for k in self.entries if k in page.editable]
        first = next((k for k in editable if page.inputs[k] is None), editable[0])
        self.entries[first].focus_set()

    def switch_basis(self, *_):
        basis = self.basis.get()
        if basis == self.previous:
            return
        self.previous = basis
        try:
            diameter, thickness = (float(self.fields[k].get().replace(',', '.')) for k in ('D', 's'))
            new = diameter + (2 if basis == 'outer' else -2)*thickness
            if not math.isfinite(new):
                raise ValueError
            self.fields['D'].set(number(new))
        except ValueError:
            self.fields['D'].set('')

    def read(self):
        values = {k: v.get() for k, v in self.fields.items()}
        values['basis'] = self.basis.get()
        self.layout = None
        try:
            answer, hint, self.layout = self.page.evaluate(values)
            return answer, hint
        finally:
            self.draw()

    def draw(self, *_):
        canvas = self.canvas
        canvas.delete('all')
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 100:
            return
        if self.layout is None:
            canvas.create_text(w/2, h/2, text='Проверьте размеры для построения схемы', fill='#50667b')
        else:
            _diagram(canvas, w, h, self.layout)

    def dispose(self):
        for variable, token in self.traces:
            variable.trace_remove('write', token)
        self.traces.clear()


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
        cx, cy = (i+.5)*w/3, h-62
        canvas.create_oval(cx-26, cy-26, cx+26, cy+26, fill='white', outline=ink, width=2)
        canvas.create_line(cx, cy, cx+32, cy, fill=guide)
        text(cx+42, cy, '0°', guide)
        canvas.create_arc(cx-17, cy-17, cx+17, cy+17, start=12, extent=70,
                          style='arc', outline=guide)
        canvas.create_line(cx+6, cy-16, cx, cy-17, arrow='last', fill=guide, arrowshape=(4, 5, 2))
        x, y = cx+26*math.cos(angle), cy-26*math.sin(angle)
        canvas.create_line(cx, cy, x, y, fill=seam, width=2)
        canvas.create_oval(x-3, y-3, x+3, y+3, fill=seam, outline='white')
        text(cx, cy+43, f"B{i+1}   {_fmt(member.inputs['B'])}°")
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
