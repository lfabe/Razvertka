"""ID 211 uses a separate file instead of the native flat-state switch."""
from razvertka.ui.pipe import number
from .export import FORMATS


STYLES = {"straight": "Прямое", "oblique": "Косое", "smooth": "Плавное"}
LABELS = dict(A="Угол при вершине, °", H="Высота", s="Толщина листа",
              L="Нахлёст", h="Отступ от верха", T="Длина перехода")


class SharpForm:
    native_flat = False

    def __init__(self, element, measurement):
        self.key = element.key
        self.title = f"{element.group}   /   {element.title}"
        self.element = element
        self.complete = measurement is None or measurement.complete
        self.inputs = (dict(A=60, H=400, s=2, L=6, h=23, T=24, ending="smooth")
                       if measurement is None else measurement.inputs)
        self.notice = ""
        if not self.complete:
            self.notice = "Проверьте модель в КОМПАСе. " + " ".join(measurement.errors.values())
        elif measurement and measurement.changes:
            self.notice = "Размеры прочитаны из модели. Изменено " + ", ".join(
                LABELS.get(k, "окончание шва").lower() for k in measurement.changes)

    def mount(self, parent, changed):
        return SharpControls(parent, self, changed)


class SharpControls:
    def __init__(self, parent, page, changed):
        import tkinter as tk
        from tkinter import ttk

        self.page = page
        self.parent = parent
        self.fields, self.outputs, self.traces = {}, {}, []
        parent.columnconfigure(0, weight=1)
        heading = ttk.Frame(parent)
        heading.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ttk.Label(heading, text="Окончание нахлёста", style="Strong.TLabel").pack(side="left")
        self.ending = tk.StringVar(parent, value=page.inputs.get("ending", ""))
        for style, title in STYLES.items():
            ttk.Radiobutton(heading, text=title, variable=self.ending, value=style,
                            state="normal" if page.complete else "disabled").pack(side="left", padx=(14, 0))
        self.canvas = tk.Canvas(parent, width=272, height=254, bg="#eef5fa", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=(0, 18))
        grid = ttk.Frame(parent)
        grid.grid(row=1, column=1, sticky="ns")
        for i, (key, label) in enumerate(LABELS.items()):
            grid.rowconfigure(i, weight=1)
            ttk.Label(grid, text=key, width=2, style="Symbol.TLabel").grid(row=i, column=0)
            ttk.Label(grid, text=label).grid(row=i, column=1, sticky="w", padx=(4, 12))
            var = tk.StringVar(parent, value=number(page.inputs.get(key)))
            entry = ttk.Entry(grid, textvariable=var, justify="right", width=11, font=("Segoe UI", 11))
            entry.grid(row=i, column=2, ipady=4)
            if not page.complete:
                entry.state(["readonly"])
            if key == "T":
                self.run = entry
                if page.inputs.get(key) == 0:
                    var.set("24")
            self.fields[key] = var
        row = ttk.Frame(parent)
        row.grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 4))
        ttk.Label(row, text="Отдельная развёртка", style="Strong.TLabel").pack(side="left")
        for name in FORMATS:
            self.outputs[name] = tk.BooleanVar(parent, value=False)
            ttk.Checkbutton(row, text=name.upper(), variable=self.outputs[name],
                            state="normal" if page.complete else "disabled").pack(side="left", padx=(14, 0))
        ttk.Label(parent, text="Контур без сторонних операций. Для вывода выберите форматы и папку.",
                  style="Muted.TLabel").grid(row=3, column=0, columnspan=2, sticky="w")
        if page.complete:
            for var in (*self.fields.values(), self.ending):
                self.traces.append((var, var.trace_add("write", changed)))

    def dispose(self):
        for var, trace in self.traces:
            var.trace_remove("write", trace)
        self.traces.clear()

    def output(self):
        from tkinter import filedialog
        formats = tuple(name for name, var in self.outputs.items() if var.get())
        if not formats:
            return ()
        folder = filedialog.askdirectory(parent=self.parent, mustexist=True,
                                        title="Папка для нового комплекта развёртки")
        return (folder, formats) if folder else None

    def read(self):
        style = self.ending.get()
        self.run.state(["disabled" if style == "straight" else "!disabled"])
        data = dict(ending=style, **{key: var.get() for key, var in self.fields.items()})
        if style == "straight":
            data["T"] = 0
        self.canvas.delete("all")
        try:
            p = self.page.element.prepare(data).geometry
        except ValueError as exc:
            if "could not convert" in str(exc):
                raise ValueError("Заполните числовые поля. Размеры в мм.") from exc
            raise
        self.draw(p)
        return data, f"Основание Ø{p.base:.2f} мм   ·   Конец шва Ø{p.stop_diameter:.2f} мм   ·   h и T вдоль оси"

    def draw(self, p):
        c = self.canvas
        ink, accent = "#245578", "#b54d14"
        # Schematic elevation and a magnified strip showing the actual width law.
        dx = min(77., max(18., 140*p.base/(2*p.height)))
        y = 26+min(160., 77*2*p.height/p.base)
        stop = 26+(y-26)*(p.height-p.stop)/p.height
        c.create_polygon(104, 26, 104-dx, y, 104+dx, y, fill="#d5e7f4", outline=ink, width=2)
        c.create_line(104, 17, 104, y+9, fill=ink, dash=(6, 4))
        c.create_line(104, stop, 104, y, fill=accent, width=4)
        c.create_line(14, 26, 14, y, fill=ink, arrow="both")
        c.create_text(14, (26+y)/2, text="H", fill=ink, anchor="e")
        c.create_text(104, 11, text=f"{p.angle:g}°", fill=ink)
        c.create_line(116, stop, 185, stop, fill=accent, dash=(3, 3))
        c.create_text(188, stop, text="h", fill=accent)
        ramp = 80 if p.runout else 0
        right = [(214+32*p.width(p.stop-p.runout*i/40)/p.lap, 32+ramp*i/40) for i in range(41)]
        c.create_polygon([(214, 32), *right, (246, 186), (214, 186)], fill="#f7ceac", outline=accent)
        c.create_text(230, 16, text="Шов", fill=accent)
        if ramp:
            c.create_line(204, 32, 204, 112, arrow="both", fill=accent)
            c.create_text(196, 72, text="T", fill=accent)
        c.create_line(214, 197, 246, 197, arrow="both", fill=accent)
        c.create_text(230, 209, text="L", fill=accent)
        c.create_text(136, 234, text="Схема  ·  размеры в мм", fill=ink)
