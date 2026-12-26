"""Shared input grid and local seam indicators for three round pipes."""
import math

from .pipe import number


def _fmt(value):
    return number(round(value, 3))


def joint_notice(before, titles, fields):
    if before is None:
        return ''
    lines = []
    if before.origin != 'root':
        lines.append(f'{before.files["root"].name}  ·  {titles[before.origin]}. '
                     'Здесь можно изменить только угол своего шва.')
    if before.changes:
        lines.append('Изменено в модели    ' + '    ·    '.join(
            f'{k}   {_fmt(a)} → {_fmt(b)}' for k, (a, b) in before.changes.items()))
    for conflict in before.conflicts.values():
        values = []
        for name, v in conflict.values.items():
            role, _, angle = name.partition('.')
            label = titles[role].replace('Патрубок ','№').split()[0]
            values.append(f'{label} {angle} {number(v)}'.replace('  ', ' '))
        lines.append(conflict.reason + ' ' + '   ·   '.join(values))
    if before.conflicts:
        old = [f'{k} = {number(before.root.inputs[k])}' for k in fields if k not in before.actual]
        lines.append('В записи    ' + '    ·    '.join(old) + '. Введите общие значения в пустые поля.')
    return '\n'.join(lines)


class ThreePipeControls:
    def __init__(self, parent, page, changed, labels, diagram):
        self.diagram = diagram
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
        for i, (k, label) in enumerate(labels.items()):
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
            self.diagram(canvas, w, h, self.layout)

    def dispose(self):
        for variable, token in self.traces:
            variable.trace_remove('write', token)
        self.traces.clear()


def seam_view(canvas,w,h,i,member):
    ink, guide, seam = '#075f9c', '#7498b1', '#b44b0b'
    angle = math.radians(member.inputs['B'])
    def text(x, y, label, color=ink):
        canvas.create_text(x, y, text=label, fill=color, font=('Segoe UI', 9, 'bold'))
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
