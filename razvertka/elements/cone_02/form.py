"""Value-only form model and Tk controls for a conical branch pipe."""
import math
from types import SimpleNamespace

from cone_dialog import FIELDS, diameter_hint, draw_cone, parse_dimensions
from geometry import Parameters


def number(value):
    if value is None:
        return ""
    # Suppress floating point noise of the B-rep without rounding small dimensions to zero.
    rounded = round(value, 6)
    if rounded and abs(rounded - value) < 1e-8:
        value = rounded
    return format(value, ".15g").replace(".", ",")


class ConeForm:
    def __init__(self, element, measurement):
        self.key = element.key
        self.editing = measurement is not None
        self.title = f"{element.group}   /   {element.title}"
        self.complete = measurement is None or measurement.complete
        self.notice = ""
        if measurement is None:
            p = Parameters()
            self.inputs = {symbol: getattr(p, attr) for attr, _, symbol in FIELDS}
            self.inputs["basis"] = "outer"
        else:
            self.inputs = {symbol: getattr(measurement, symbol) for _, _, symbol in FIELDS}
            self.inputs["basis"] = measurement.basis
            notes = []
            if measurement.changes:
                changed = [f"{key}   {number(old)} → {number(new)} мм"
                           for key, (old, new) in measurement.changes.items()]
                notes.append("Изменено в модели   " + "    ·    ".join(changed))
            for key, reason in measurement.errors.items():
                notes.append(f"{key} — {reason}" if key != "model" else reason)
            if not self.complete:
                notes.append("Перестроение недоступно. Проверьте геометрию в КОМПАСе.")
            self.notice = "\n".join(notes)

    def profile(self):
        """Draw the measured elevation even when the trim cannot be measured."""
        D, d, h, s = (self.inputs[key] for key in ("D", "d", "H", "s"))
        if not all(v and math.isfinite(v) and v > 0 for v in (D, d, h, s)) or D <= d:
            return None
        step = s * math.hypot(1, (D-d)/(2*h))
        offset = 2*step if self.inputs["basis"] == "inner" else 0
        return SimpleNamespace(bottom=D+offset, top=d+offset, height=h, radial_step=lambda: step)

    def mount(self, parent, changed):
        return ConeControls(parent, self, changed)


class ConeControls:
    def __init__(self, parent, page, changed):
        import tkinter as tk
        from tkinter import ttk

        self.inner = tk.BooleanVar(parent, value=page.inputs["basis"] == "inner")
        self.editing = page.editing
        self.changed = changed
        self.traces = []
        self.radios = []
        self.fields = {}
        self.entries = []
        self.params = page.profile()
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        basis = ttk.Frame(parent)
        basis.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        ttk.Label(basis, text="Диаметры", style="Strong.TLabel").pack(side="left")
        for text, value in (("Наружные", False), ("Внутренние", True)):
            button = ttk.Radiobutton(basis, text=text, variable=self.inner, value=value)
            self.radios.append(button)
            button.pack(side="left", padx=(14, 0))
            if not page.complete:
                button.state(["disabled"])
        ttk.Label(basis, text="Размеры в мм", style="Muted.TLabel").pack(side="right")
        self.canvas = tk.Canvas(parent, width=274, height=254, bg="#eef5fa", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=(0, 22))
        self.canvas.bind("<Configure>", self.draw)
        grid = ttk.Frame(parent)
        grid.grid(row=1, column=1, sticky="ns")
        for i, (_, label, key) in enumerate(FIELDS):
            grid.rowconfigure(i, weight=1)
            ttk.Label(grid, text=key, width=2, style="Symbol.TLabel").grid(row=i, column=0)
            ttk.Label(grid, text=label).grid(row=i, column=1, sticky="w", padx=(5, 14))
            var = tk.StringVar(parent, value=number(page.inputs[key]))
            entry = ttk.Entry(grid, textvariable=var, justify="right", width=12, font=("Segoe UI", 11))
            entry.grid(row=i, column=2, ipady=4)
            entry.bind("<FocusIn>", lambda e: e.widget.after_idle(e.widget.selection_range, 0, "end"))
            if not page.complete:
                entry.state(["readonly"])
            self.fields[key] = var
            self.entries.append(entry)
        if page.complete:
            for var in self.fields.values():
                self.traces.append((var, var.trace_add("write", changed)))
            self.traces.append((self.inner, self.inner.trace_add("write", self.switch_basis)))
            parent.after_idle(self.entries[0].focus_set)

    def dispose(self):
        # Tcl owns the callbacks registered on variables, independently of the widgets.
        for var, token in self.traces:
            var.trace_remove("write", token)
        self.traces.clear()

    def switch_basis(self, *_):
        p = self.params
        if self.editing and p is not None:
            offset = 2*p.radial_step() if self.inner.get() else 0
            self.fields["D"].set(number(p.bottom - offset))
            self.fields["d"].set(number(p.top - offset))
        self.changed()

    def draw(self, *_):
        self.canvas.delete("all")
        if self.params is not None:
            draw_cone(self.canvas, self.params, self.inner.get())
        else:
            self.canvas.create_text(self.canvas.winfo_width()/2, self.canvas.winfo_height()/2,
                                    text="Нет данных для схемы", fill="#50667b", font=("Segoe UI", 10))

    def read(self):
        self.params = None
        try:
            self.params = parse_dimensions([var.get() for var in self.fields.values()], inner=self.inner.get())
        finally:
            if self.editing:
                for button in self.radios:
                    button.state(["!disabled"] if self.params is not None else ["disabled"])
            self.draw()
        values = {key: var.get() for key, var in self.fields.items()}
        values["basis"] = "inner" if self.inner.get() else "outer"
        return values, diameter_hint(self.params, self.inner.get())
