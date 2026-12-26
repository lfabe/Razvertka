"""Segmented-elbow page, with a role selector for independent seam angles."""
import math

from razvertka.composite.model import KitError
from razvertka.composite.round_members import with_shifts
from razvertka.ui.pipe import number
from .geometry import DIMENSIONS, MAX_SECTORS, roles, seams, sector_count, titles


_DEFAULT = dict(basis='outer', D=200., R=300., A=90., L1=100., L2=150.,
                s=2., L=6., m=2, B1=90., B2=90., B3=90., B4=90.)
_LABELS = dict(D='Диаметр', s='Толщина стенки', L='Нахлёст', R='Радиус по оси',
               A='Угол поворота, °', L1='Прямой вход', L2='Прямой выход', m='Средних секторов')


def resize_seams(values, count, saved=None):
    """Keep raw text by role, including sectors hidden while typing a count."""
    if saved is None:
        saved = {}
    saved.update({r: values[k] for r,k in seams(len(values)-2).items()})
    return {k: saved.get(r, '90') for r,k in seams(count).items()}


def _notice(before, labels):
    if before is None:
        return ''
    if before.origin != 'root':
        return (f'{before.files["root"].name}  ·  {labels[before.origin].capitalize()}. '
                'Здесь можно изменить только угол своего шва.')
    lines = ['Число секторов закреплено. Для другого состава создайте новый комплект.']
    if before.changes:
        lines.append('Изменено в модели    ' + '    ·    '.join(
            f'{k}   {number(a)} → {number(b)}' for k, (a, b) in before.changes.items()))
    for conflict in before.conflicts.values():
        pairs = []
        for name, value in conflict.values.items():
            role, _, cut = name.partition('.')
            pairs.append(f'{labels.get(role, role)} {cut} {number(value)}'.replace('  ', ' '))
        lines.append(conflict.reason + ' ' + ', '.join(pairs))
    if before.conflicts:
        lines.append('Задайте недостающие размеры в пустых полях.')
    return '\n'.join(lines)


class ElbowForm:
    composite = True
    native_flat = False
    complete = True

    def __init__(self, element, before):
        self.element = element
        self.key = element.key
        self.title = f'{element.group}   /   {element.title}'
        self.editing = before is not None
        self.origin = before.origin if before else 'root'
        model = before.root.inputs if before else _DEFAULT
        self.count = model['m']
        keys = element.editable_fields(self.origin, model)
        self.editable = tuple(k for k in keys if not self.editing or k != 'm')
        self.inputs = {k: before.actual.get(k) for k in model} if before else _DEFAULT.copy()
        self.notice = _notice(before, titles(self.count))
        self.shifts = ({r: before.measurements[r].shift for r in roles(self.count)[1:-1]}
                       if before else {})
        self.poses = {k: v.pose for k,v in before.placements.items()} if before else {}

    def evaluate(self, fields):
        try:
            layout = self.element.prepare(fields)
            if self.editing:
                if layout.inputs['m'] != self.count:
                    raise ValueError('Для другого числа секторов создайте новый комплект.')
                layout = with_shifts(layout, self.shifts)
        except KitError as exc:
            raise ValueError(str(exc)) from exc
        inputs = dict(layout.inputs)
        count = inputs['m']
        angle = layout.members[0].inputs['A']
        h = layout.members[1].inputs['H']
        fmt = lambda x: number(round(x, 3))
        hint = [f"Звеньев   {count+2}    ·    Стыков   {count+1}    ·    Срез   {fmt(angle)}°",
                f"По внешней стороне, мм    Вход   {fmt(layout.members[0].inputs['H'])}    "
                f"Сектор   {fmt(h)}    Выход   {fmt(layout.members[-1].inputs['H'])}"]
        labels = titles(count)
        moved = [labels[m.role] for m in layout.members if m.role in self.poses
                 and self.element.moved(self.poses[m.role], m.pose, layout)]
        if len(moved) > 5:
            hint.append(f'Изменят положение {len(moved)} из {count+2} звеньев. Список появится перед записью.')
        elif moved:
            hint.append('Переместятся — ' + ', '.join(moved))
        if self.origin != 'root':
            inputs = {k: inputs[k] for k in self.editable}
        return inputs, '\n'.join(hint), layout

    def mount(self, parent, changed):
        return ElbowControls(parent, self, changed)


class ElbowControls:
    def __init__(self, parent, page, changed):
        import tkinter as tk
        from tkinter import ttk

        self.parent, self.page, self.changed = parent, page, changed
        self.fields, self.entries, self.traces = {}, {}, []
        self.layout = None
        self.basis = tk.StringVar(parent, value=page.inputs['basis'])
        self.previous = self.basis.get()
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        bar = ttk.Frame(parent)
        bar.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 10))
        ttk.Label(bar, text='Диаметр', style='Strong.TLabel').pack(side='left')
        for key, title in (('outer','Наружный'), ('inner','Внутренний')):
            radio = ttk.Radiobutton(bar, text=title, variable=self.basis, value=key)
            radio.pack(side='left', padx=(12,0))
            if 'basis' not in page.editable:
                radio.state(['disabled'])
        ttk.Label(bar, text='Размеры в мм   ·   0° ≤ B < 360°', style='Muted.TLabel').pack(side='right')
        self.canvas = tk.Canvas(parent, width=410, height=390, bg='#eff6fb', highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky='nsew', padx=(0, 20))
        self.canvas.bind('<Configure>', self.draw)
        grid = ttk.Frame(parent)
        grid.grid(row=1, column=1, sticky='ns')
        for i, (key, label) in enumerate(_LABELS.items()):
            top = 9 if key == 'R' else 1
            ttk.Label(grid, text=key, style='Symbol.TLabel', width=3).grid(row=i, column=0, pady=(top, 1))
            ttk.Label(grid, text=label).grid(row=i, column=1, sticky='w', padx=(3, 12), pady=(top, 1))
            var = tk.StringVar(parent, value=number(page.inputs[key]))
            options = dict(textvariable=var, justify='right', width=15, font=('Segoe UI', 11))
            if key == 'm' and not page.editing:
                entry = ttk.Spinbox(grid, from_=1, to=MAX_SECTORS, **options)
            else:
                entry = ttk.Entry(grid, **options)
            entry.grid(row=i, column=2, sticky='ew', ipady=3, pady=(top, 1))
            self.entries[key], self.fields[key] = entry, var
            if key in page.editable:
                entry.bind('<FocusIn>', lambda e: e.widget.selection_range(0, 'end'))
                self.watch(var, self.resize if key == 'm' else changed)
            else:
                entry.state(['readonly'])

        ttk.Separator(grid).grid(row=8, column=0, columnspan=3, sticky='ew', pady=(12, 10))
        ttk.Label(grid, text='Продольный шов', style='Strong.TLabel').grid(
            row=9, column=0, columnspan=3, sticky='w', pady=(0, 5))
        self.selector = ttk.Combobox(grid, state='readonly', font=('Segoe UI', 10), width=26)
        self.selector.grid(row=10, column=0, columnspan=3, sticky='ew', ipady=2)
        self.selector.bind('<<ComboboxSelected>>', self.select)
        self.symbol = ttk.Label(grid, style='Symbol.TLabel')
        self.symbol.grid(row=11, column=0, pady=(7, 1))
        ttk.Label(grid, text='Угол шва, °').grid(row=11, column=1, sticky='w', padx=(3, 12), pady=(7, 1))
        self.seam = ttk.Entry(grid, justify='right', width=15, font=('Segoe UI', 11))
        self.seam.grid(row=11, column=2, sticky='ew', ipady=3, pady=(7, 1))
        self.seam.bind('<FocusIn>', lambda e: e.widget.selection_range(0, 'end'))
        self.count = page.count
        self.saved_angles = {}
        self.variables = {}
        self.active = page.origin if page.origin != 'root' else 'inlet'
        self.rebuild({k: number(page.inputs[k]) for k in seams(self.count).values()})
        if page.origin != 'root':
            self.selector.state(['disabled'])
            self.seam.focus_set()
        else:
            first = next((k for k in DIMENSIONS if page.inputs[k] is None), 'D')
            self.entries[first].focus_set()
        self.watch(self.basis, self.switch_basis)

    def watch(self, var, action):
        self.traces.append((var, var.trace_add('write', action)))

    def switch_basis(self, *_):
        base = self.basis.get()
        if base == self.previous:
            return
        self.previous = base
        try:
            d, s = (float(self.fields[k].get().replace(',', '.')) for k in ('D', 's'))
            self.fields['D'].set(number(d+(2 if base == 'outer' else -2)*s))
        except (ValueError, OverflowError):
            self.fields['D'].set('')

    def resize(self, *_):
        try:
            count = sector_count(self.fields['m'].get())
        except KitError:
            self.changed()
            return
        if count != self.count:
            values = resize_seams({k: v.get() for k,v in self.variables.items()}, count, self.saved_angles)
            self.count = count
            self.rebuild(values)
        self.changed()

    def rebuild(self, values):
        import tkinter as tk
        for k, var in self.variables.items():
            token = next(token for obj, token in self.traces if obj is var)
            var.trace_remove('write', token)
            self.traces.remove((var, token))
            self.fields.pop(k)
        self.variables = {k: tk.StringVar(self.parent, value=v) for k,v in values.items()}
        for k, var in self.variables.items():
            self.fields[k] = var
            self.watch(var, self.changed)
        labels = titles(self.count)
        choices = [f'{k}    ·    {labels[r].capitalize()}' for r,k in seams(self.count).items()]
        self.selector['values'] = choices
        order = roles(self.count)
        self.selector.current(order.index(self.active) if self.active in order else 0)
        self.select()

    def select(self, *_):
        i = self.selector.current()
        self.active = roles(self.count)[i]
        k = f'B{i+1}'
        self.symbol.configure(text=k)
        self.seam.configure(textvariable=self.variables[k])
        self.draw()

    def read(self):
        values = {k: v.get() for k,v in self.fields.items()}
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
        if self.layout is None or self.layout.inputs['m'] != self.count:
            canvas.create_text(w/2, h/2, text='Проверьте размеры для построения схемы', fill='#50667b')
            return
        _diagram(canvas, w, h, self.layout, self.active)

    def dispose(self):
        for variable, token in self.traces:
            variable.trace_remove('write', token)
        self.traces.clear()


def _diagram(c, w, h, layout, active):
    """True-scale elevation. The selected seam is also shown in its local plane."""
    v = layout.inputs
    turn = math.radians(v['A'])
    r = v['D']/2 + (v['s'] if v['basis'] == 'inner' else 0.)
    radius = v['R']
    co, si = math.cos(turn), math.sin(turn)
    ink, guide, seam = '#075f9c', '#7498b1', '#b44b0b'

    def rail(offset):
        a = radius+offset
        return [(a, -v['L1']),
                *((j.center[0]*a/radius, j.center[1]*a/radius) for j in layout.joints),
                (a*co-v['L2']*si, a*si+v['L2']*co)]

    outside, inside = rail(r), rail(-r)
    xs, ys = zip((0.,0.), *outside, *inside)
    view_h = h-100
    scale = min((w-94)/(max(xs)-min(xs)), (view_h-80)/(max(ys)-min(ys)))
    cx = (w-(max(xs)+min(xs))*scale)/2
    cy = (view_h+(max(ys)+min(ys))*scale)/2

    def draw(p):
        return cx+p[0]*scale, cy-p[1]*scale

    def label(x, y, text, color=ink, anchor='center'):
        c.create_text(x, y, text=text, fill=color, font=('Segoe UI', 9, 'bold'), anchor=anchor)

    def dim(start, end, normal, text):
        dx, dy = normal
        a, b = draw(start)
        e, f = draw(end)
        if math.hypot(a-e,b-f) < 5:
            return
        c.create_line(a+dx*15, b+dy*15, e+dx*15, f+dy*15,
                      fill=ink, arrow='both', arrowshape=(4, 5, 2))
        label((a+e)/2+dx*28, (b+f)/2+dy*28, text)

    outer, inner = [list(map(draw, rail)) for rail in (outside, inside)]
    selected = next(i for i,m in enumerate(layout.members) if m.role == active)
    for i, member in enumerate(layout.members):
        c.create_polygon(outer[i], outer[i+1], inner[i+1], inner[i], outline=ink,
                         width=2 if i == selected else 1,
                         fill='#badff7' if i == selected else '#dcedf7')
        b = math.radians(member.inputs['B'])
        a, end = map(draw, rail(r*math.cos(b))[i:i+2])
        c.create_line(*a, *end, fill=seam if i == selected else '#b58360',
                      width=2 if i == selected else 1,
                      dash=(4, 3) if member.pose.y[2]*math.sin(b) < -1e-8 else ())
    c.create_line(list(map(draw, rail(0.))), fill=guide, dash=(6, 3, 1, 3))
    c.create_line(cx, cy, *draw((radius*co, radius*si)), fill=guide, dash=(3, 3))
    c.create_line(cx, cy, *draw((radius, 0.)), fill=ink, arrow='last', arrowshape=(5, 6, 2))
    label(cx+(radius-r)*scale*.48, cy+12, 'R')
    ar = (radius-r)*scale*.52
    if ar > 9:
        c.create_arc(cx-ar, cy-ar, cx+ar, cy+ar, start=0., extent=v['A'],
                     style='arc', outline=ink, width=1)
        label(cx+(ar+10)*math.cos(turn/2), cy-(ar+10)*math.sin(turn/2), 'A')
    dim(outside[0], (radius+r, 0.), (1.,0.), 'L1')
    dim(outside[-1], ((radius+r)*co, (radius+r)*si), (co,-si), 'L2')
    dim((radius-v['D']/2,-v['L1']), (radius+v['D']/2,-v['L1']), (0.,1.), 'D')

    angle = layout.members[selected].inputs['B']
    a = math.radians(angle)
    c.create_line(14, view_h, w-14, view_h, fill='#cbdfe9')
    x, y = 62, h-50
    c.create_oval(x-33, y-33, x+33, y+33, fill='white', outline=ink, width=2)
    c.create_line(x, y, x+42, y, fill=guide)
    c.create_arc(x-20, y-20, x+20, y+20, start=12, extent=72, style='arc', outline=guide)
    c.create_line(x+6, y-19, x, y-20, arrow='last', fill=guide, arrowshape=(4, 5, 2))
    label(x+53, y, '0°', guide)
    u, p = x+33*math.cos(a), y-33*math.sin(a)
    c.create_line(x,y,u,p, fill=seam, width=2)
    c.create_oval(u-4,p-4,u+4,p+4, fill=seam, outline='white')
    label(140, y-22, f"B{selected+1}   ·   {titles(v['m'])[active].capitalize()}   "
          f"{number(round(angle, 3))}°", seam, 'w')
    c.create_text(140, y+12, text='0° со стороны внешнего радиуса\nВид с локальной стороны +Z',
                  fill='#466178', font=('Segoe UI', 9), anchor='w')
