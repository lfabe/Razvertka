"""Russian dimension entry for the KOMPAS sheet cone macro."""
import math
from geometry import Parameters

FIELDS = (
    ("bottom", "Большой диаметр", "D"),
    ("top", "Малый диаметр", "d"),
    ("height", "Высота", "H"),
    ("thickness", "Толщина листа", "s"),
    ("lap", "Ширина нахлёста", "L"),
)


def parse_dimensions(values, *, inner=False):
    numbers = []
    for (_, label, _), text in zip(FIELDS, values):
        try:
            value = float(text.strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"Введите число в поле «{label}».") from None
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"В поле «{label}» нужно число больше нуля.")
        numbers.append(value)
    if len(numbers) != len(FIELDS):
        raise ValueError("Заполните все пять размеров.")
    return Parameters.for_cone(*numbers, inner=inner)


def diameter_hint(p, inner):
    label = "Наружные" if inner else "Внутренние"
    offset = 0 if inner else 2*p.radial_step()
    return (f"{label} диаметры    D = {p.bottom-offset:.3f} мм    "
            f"d = {p.top-offset:.3f} мм").replace(".", ",")


def draw_cone(canvas, p, inner=False):
    """Dimensioned elevation, scaled to the current diameters and height."""
    canvas.delete("all")
    w, h = canvas.winfo_width(), canvas.winfo_height()
    if w < 100 or h < 100:
        return
    ink, accent, guide = "#235578", "#0063ac", "#8ba9bf"
    scale = min((w-100)/p.bottom, (h-100)/p.height)
    cx, cy = w/2-14, h/2
    r, t = scale*p.bottom/2, scale*p.top/2
    y, z = cy-scale*p.height/2, cy+scale*p.height/2
    canvas.create_polygon(cx-t,y,cx+t,y,cx+r,z,cx-r,z,
                          outline=ink, fill="#deedf8", width=2)
    step = scale*p.radial_step()
    for side in (-1, 1):
        canvas.create_line(cx+side*(t-step),y,cx+side*(r-step),z,
                           fill=accent if inner else guide, dash=(4, 3))
    canvas.create_line(cx,y-12,cx,z+12,fill=guide,dash=(9,3,2,3))
    x = cx+r+23
    for radius, edge, sign, symbol in [(t,y,-1,"d"),(r,z,1,"D")]:
        canvas.create_line(cx+radius+3,edge,x+5,edge,fill=guide)
        if inner:
            radius -= step
        level = edge + 23*sign
        for side in [-1,1]:
            u = cx+side*radius
            canvas.create_line(u,edge+sign*3,u,level+sign*5,fill=guide)
        canvas.create_line(cx-radius,level,cx+radius,level,arrow="both",fill=accent)
        canvas.create_text(cx,level+sign*14,text=symbol,fill=accent,font=("Segoe UI",10,"bold"))
    canvas.create_line(x,y,x,z,arrow="both",fill=accent)
    canvas.create_text(x+13,cy,text="H",fill=accent,font=("Segoe UI",10,"bold"))


def show_dialog(create, initial, unfold=False):
    import tkinter as tk
    from tkinter import ttk
    from concurrent.futures import ThreadPoolExecutor
    import traceback

    root = tk.Tk()
    root.title("Листовой конус · КОМПАС-3D v24")
    root.withdraw()
    root.configure(bg="white")
    root.option_add("*Font", ("Segoe UI", 10))
    ink, muted, blue = "#192d40", "#485e70", "#005fa8"
    style = ttk.Style(root)
    style.configure("TCheckbutton", background="white", font=("Segoe UI", 10))
    style.configure("TRadiobutton", background="white", font=("Segoe UI", 10))
    style.configure("TButton", font=("Segoe UI", 10), padding=(8, 4))

    def label(parent, text, **options):
        return tk.Label(parent, text=text, bg="white", fg=options.pop("fg", ink), **options)

    body = tk.Frame(root, bg="white", padx=22, pady=18)
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(2, weight=1)
    label(body, "Конус с нахлёстом", font=("Segoe UI", 15, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w")
    mode = tk.Frame(body, bg="white")
    mode.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 14))
    label(mode, "Диаметры").pack(side="left")
    inner = tk.BooleanVar(value=False)
    radios = []
    for title, value in (("Наружные", False), ("Внутренние", True)):
        radio = ttk.Radiobutton(mode, text=title, variable=inner, value=value)
        radio.pack(side="left", padx=(14, 0))
        radios.append(radio)
    label(mode, "Все размеры в мм", fg=muted).pack(side="right")
    preview = tk.Canvas(body, width=247, height=238, bg="#f3f8fc", highlightthickness=0)
    preview.grid(row=2, column=0, sticky="nsew", padx=(0, 20))
    form = tk.Frame(body, bg="white")
    form.grid(row=2, column=1, sticky="ns")
    fields = []
    entries = []
    for i, (key, name, symbol) in enumerate(FIELDS):
        form.rowconfigure(i, weight=1)
        label(form, symbol, fg=blue, font=("Segoe UI", 10, "bold"), width=2).grid(row=i, column=0)
        label(form, name).grid(row=i, column=1, sticky="w", padx=(5, 14))
        value = tk.StringVar(value=format(getattr(initial, key), ".12g").replace(".", ","))
        fields.append(value)
        entry = ttk.Entry(form, textvariable=value, justify="right", width=10, font=("Segoe UI", 11))
        entry.grid(row=i, column=2, ipady=4)
        entry.bind("<FocusIn>", lambda e: e.widget.after_idle(e.widget.selection_range, 0, "end"))
        entries.append(entry)
    flat = tk.BooleanVar(value=unfold)
    toggle = ttk.Checkbutton(form, text="Показать развёртку", variable=flat)
    toggle.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 2))
    status = label(body, "", fg=muted, justify="left", anchor="w", wraplength=530)
    status.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(14, 12))
    bottom = tk.Frame(body, bg="white")
    bottom.grid(row=4, column=0, columnspan=2, sticky="ew")
    busy = False
    params = None
    pool = ThreadPoolExecutor(max_workers=1)

    def close(*_):
        if not busy:
            root.destroy()

    def refresh(*_):
        nonlocal params
        if busy:
            return
        try:
            params = parse_dimensions([v.get() for v in fields], inner=inner.get())
        except ValueError as exc:
            params = None
            status.configure(text=str(exc), fg="#b12525")
            preview.delete("all")
            build.configure(state="disabled")
        else:
            draw_cone(preview, params, inner.get())
            status.configure(text=diameter_hint(params, inner.get()), fg=muted)
            build.configure(state="normal")

    def set_busy(flag):
        nonlocal busy
        busy = flag
        for widget in [*radios, *entries, toggle, cancel, build]:
            widget.configure(state="disabled" if flag else "normal")
        build.configure(text="Построение…" if flag else "Построить")

    def finish(future):
        if not future.done():
            root.after(100, finish, future)
            return
        set_busy(False)
        try:
            future.result()
        except Exception as exc:
            traceback.print_exc()
            status.configure(text=str(exc), fg="#b12525")
        else:
            status.configure(text="Деталь создана в КОМПАСе. Развёртка проверена.", fg="#116638")

    def submit(*_):
        if busy or params is None:
            return
        set_busy(True)
        status.configure(text="КОМПАС строит конус и проверяет шов и развёртку…", fg=blue)
        future = pool.submit(create, params, flat.get())
        root.after(100, finish, future)

    build = tk.Button(bottom, text="Построить", command=submit, bg=blue, fg="white",
                      activebackground="#00487f", activeforeground="white", disabledforeground="#cde2f5",
                      font=("Segoe UI", 10, "bold"), relief="flat", width=15, pady=6)
    build.pack(side="right")
    cancel = ttk.Button(bottom, text="Закрыть", command=close)
    cancel.pack(side="right", padx=10)
    root.protocol("WM_DELETE_WINDOW", close)
    root.bind("<Escape>", close)
    root.bind("<Return>", submit)
    preview.bind("<Configure>", lambda _: draw_cone(preview, params, inner.get()) if params else None)
    for value in [inner, *fields]:
        value.trace_add("write", refresh)
    refresh()
    root.update_idletasks()
    w, h = root.winfo_reqwidth(), root.winfo_reqheight()
    root.minsize(w, h)
    root.geometry(f"+{max(0,(root.winfo_screenwidth()-w)//2)}+{max(0,(root.winfo_screenheight()-h)//2)}")
    root.deiconify()
    root.after(100, entries[0].focus_force)
    try:
        root.mainloop()
    finally:
        pool.shutdown(wait=True)
