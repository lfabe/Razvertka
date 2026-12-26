"""One Tk event loop per command. Only the worker thread owns the COM session."""
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from razvertka.commands import execute


def _long_message(text, rows=18):
    return sum(max(1, (len(line)+79)//80) for line in text.splitlines()) > rows


def _details(parent, text, *, rows=16, fg="#1a3449", bg="white"):
    """Keep the action buttons reachable, even for a hundred linked documents."""
    frame = ttk.Frame(parent)
    view = tk.Text(frame, width=80, height=rows, wrap="word", relief="flat",
                   bg=bg, fg=fg, padx=8, pady=6, font=("Segoe UI", 10))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=view.yview)
    view.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    view.pack(side="left", fill="both", expand=True)
    view.insert("1.0", text)
    view.configure(state="disabled")
    return frame


def _long_question(root, title, text):
    win = tk.Toplevel(root)
    win.withdraw()
    win.transient(root)
    win.title(title)
    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)
    _details(body, text, rows=18).pack(fill="both", expand=True)
    buttons = ttk.Frame(body)
    buttons.pack(fill="x", pady=(12, 0))
    accepted = False

    def accept():
        nonlocal accepted
        accepted = True
        win.destroy()

    confirm = ttk.Button(buttons, text="Подтвердить", command=accept)
    confirm.pack(side="right")
    cancel = ttk.Button(buttons, text="Отмена", command=win.destroy)
    cancel.pack(side="right", padx=10)
    win.bind("<Escape>", lambda _: win.destroy())
    win.bind("<Return>", lambda event: accept() if event.widget is confirm else win.destroy())
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    win.minsize(w, h)
    win.geometry(f"+{max(0, (win.winfo_screenwidth()-w)//2)}+{max(0, (win.winfo_screenheight()-h)//2)}")
    win.deiconify()
    win.grab_set()
    cancel.focus_set()
    root.wait_window(win)
    return accepted


class Window:
    _topmost_timer = None
    _close_timer = None

    def __init__(self, root, mode):
        self.root = root
        self.controls = None
        self.reply = None
        self.done = False
        self.title = "Развёртки с нахлёстом"
        self.mode = mode
        self.root.title(self.title + (" · Изменить" if mode == "edit" else " · Создать"))
        root.withdraw()
        root.configure(bg="white")
        root.option_add("*Label.Font", ("Segoe UI", 10))
        style = ttk.Style(root)
        for name in ("TFrame", "TLabel", "TRadiobutton", "TCheckbutton"):
            style.configure(name, background="white", foreground="#1a3449", font=("Segoe UI", 10))
        style.configure("Strong.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Muted.TLabel", foreground="#526a7c")
        style.configure("Symbol.TLabel", foreground="#0767a5", font=("Segoe UI", 11, "bold"))
        style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("TButton", font=("Segoe UI", 10), padding=(10, 5))
        root.protocol("WM_DELETE_WINDOW", self.cancel)
        root.bind("<Escape>", self.cancel)
        root.bind("<Return>", self.submit)
        self.body = ttk.Frame(root, padding=(22, 18))
        self.body.pack(fill="both", expand=True)
        self.busy("Чтение модели…" if mode == "edit" else "Подключение к КОМПАСу…")

    def clear(self):
        self.cancel_timers()
        self.release_controls()
        for child in self.body.winfo_children():
            child.destroy()

    def release_controls(self):
        if self.controls is not None:
            self.controls.dispose()
            self.controls = None

    def cancel_timers(self):
        # A later Tk interpreter on this thread can receive an old Tcl event.
        for token in (self._topmost_timer, self._close_timer):
            if token is not None:
                self.root.after_cancel(token)
        self._topmost_timer = self._close_timer = None

    def layout(self):
        self.cancel_timers()
        root = self.root
        root.minsize(1, 1)
        root.geometry("")
        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        x = max(0, (root.winfo_screenwidth() - w)//2)
        y = max(0, (root.winfo_screenheight() - h)//2)
        root.minsize(w, h)
        root.geometry(f"+{x}+{y}")
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        self._topmost_timer = root.after(350, lambda: root.attributes("-topmost", False))

    def busy(self, text):
        self.clear()
        ttk.Label(self.body, text=text, style="Strong.TLabel").pack(anchor="w", pady=(2, 12))
        bar = ttk.Progressbar(self.body, mode="indeterminate", length=350)
        bar.pack(fill="x")
        bar.start(15)
        self.layout()

    def present(self, prompt, reply):
        self.reply = reply
        self.prompt = prompt
        self.clear()
        header = ttk.Frame(self.body)
        header.pack(fill="x", pady=(0, 14))
        self.flat = tk.BooleanVar(self.root, value=prompt.flat)
        if prompt.edit:
            ttk.Label(header, text=prompt.pages[0].title, style="Title.TLabel").pack(anchor="w")
            ttk.Label(header, text=prompt.document, style="Muted.TLabel",
                      wraplength=560).pack(anchor="w", pady=(4, 0))
        else:
            ttk.Label(header, text="Создать", style="Title.TLabel").pack(side="left", padx=(0, 20))
            self.picker = ttk.Combobox(header, state="readonly", font=("Segoe UI", 11),
                                       values=[p.title for p in prompt.pages])
            self.picker.pack(side="left", fill="x", expand=True, ipady=3)
            self.picker.current(0)
            self.picker.bind("<<ComboboxSelected>>", lambda _: self.select(self.picker.current()))
        self.panel = ttk.Frame(self.body)
        self.panel.pack(fill="both", expand=True)
        self.notice = tk.Label(self.body, justify="left", anchor="w", wraplength=580,
                               bg="#fff3d8", fg="#744608", padx=10, pady=8)
        self.details = None
        self.status = tk.Label(self.body, justify="left", anchor="w", bg="white", wraplength=580)
        self.status.pack(fill="x", pady=(12, 8))
        ttk.Separator(self.body).pack(fill="x", pady=(4, 12))
        buttons = ttk.Frame(self.body)
        buttons.pack(fill="x")
        self.toggle = ttk.Checkbutton(buttons, text="Показать развёртку", variable=self.flat)
        self.toggle.pack(side="left")
        self.build = tk.Button(buttons, text="Перестроить" if prompt.edit else "Построить",
                               command=self.submit, bg="#0065a8", fg="white", activebackground="#004b80",
                               activeforeground="white", disabledforeground="#657787",
                               font=("Segoe UI", 10, "bold"), relief="flat", width=15, pady=6)
        self.build.pack(side="right")
        self.cancel_button = ttk.Button(buttons, text="Отмена", command=self.cancel)
        self.cancel_button.pack(side="right", padx=10)
        self.select(0)

    def select(self, index):
        self.release_controls()
        for child in self.panel.winfo_children():
            child.destroy()
        self.page = self.prompt.pages[index]
        kit = getattr(self.page, "composite", False)
        self.notice.configure(wraplength=680 if kit else 580)
        self.status.configure(wraplength=700 if kit else 580)
        if kit:
            label = "Перестроить и сохранить комплект" if self.prompt.edit else "Создать комплект…"
            self.build.configure(text=label, width=0, padx=15)
        else:
            self.build.configure(text="Перестроить" if self.prompt.edit else "Построить", width=15, padx=0)
        self.controls = self.page.mount(self.panel, self.refresh)
        self.notice.pack_forget()
        if self.details is not None:
            self.details.destroy()
            self.details = None
        if _long_message(self.page.notice or "", 4):
            self.details = _details(self.body, self.page.notice, rows=3, fg="#744608", bg="#fff3d8")
            self.details.pack(before=self.status, fill="x", pady=(10, 0))
        elif self.page.notice:
            self.notice.configure(text=self.page.notice)
            self.notice.pack(before=self.status, fill="x", pady=(10, 0))
        if getattr(self.page, "native_flat", True):
            self.toggle.pack(side="left")
            self.toggle.state(["!disabled"] if self.page.complete else ["disabled"])
        else:
            self.toggle.pack_forget()
        self.refresh()
        self.layout()

    def refresh(self, *_):
        self.values = None
        if not self.page.complete:
            self.status.configure(text="Неизвестные размеры оставлены пустыми.", fg="#9b351e")
        else:
            try:
                self.values, hint = self.controls.read()
                self.status.configure(text=hint, fg="#466178")
            except (ValueError, ArithmeticError) as exc:
                self.status.configure(text=str(exc), fg="#aa3023")
        enabled = self.values is not None
        self.build.configure(state="normal" if enabled else "disabled",
                             bg="#0065a8" if enabled else "#e1e8ee")

    def cancel(self, *_):
        if self.done:
            self.root.quit()
        elif self.reply is not None:
            reply, self.reply = self.reply, None
            self.root.withdraw()
            reply.set_result(None)

    def submit(self, event=None):
        if self.done:
            self.root.quit()
        elif self.reply is not None and event is not None and event.widget is self.cancel_button:
            self.cancel()
            return "break"
        elif self.reply is not None and self.values is not None:
            native = getattr(self.page, "native_flat", True)
            kit = getattr(self.page, "composite", False)
            output = () if native or kit else self.controls.output()
            if output is None:
                return "break"
            reply, self.reply = self.reply, None
            answer = self.page.key, self.values, native and self.flat.get()
            if output:
                answer += (output,)
            if kit:
                self.busy("Проверка комплекта…" if self.prompt.edit else "Подготовка комплекта…")
            else:
                self.busy("Перестроение и проверка развёртки…" if self.prompt.edit
                          else "Построение и проверка развёртки…")
            reply.set_result(answer)

    def finish(self, result):
        self.done = True
        if result.message:
            self.clear()
            color = "#922d20" if result.warning else "#135e4a"
            if _long_message(result.message, 12):
                _details(self.body, result.message, fg=color).pack(fill="both", expand=True)
            else:
                tk.Label(self.body, text=result.message, fg=color, bg="white", justify="left",
                         wraplength=520, font=("Segoe UI", 11)).pack(anchor="w")
            ttk.Button(self.body, text="Закрыть", command=self.root.quit).pack(anchor="e", pady=(14, 0))
            self.layout()
            if not result.warning:
                self._close_timer = self.root.after(3200, self.root.quit)
        else:
            self.root.quit()


def _question(root, kind, payload):
    if kind == "destination":
        folder = filedialog.askdirectory(parent=root, mustexist=True,
                                        title="Выберите папку для нового комплекта")
        if not folder:
            return None
        name = simpledialog.askstring("Новый комплект", "Имя сборки и новой папки",
                                      initialvalue=payload, parent=root)
        return (Path(folder), name) if name is not None else None
    if kind == "original":
        reason, folder = payload
        if not messagebox.askokcancel("Укажите исходную деталь", reason, parent=root, default="cancel"):
            return None
        path = filedialog.askopenfilename(parent=root, title="Исходная деталь комплекта",
                                          initialdir=str(folder), filetypes=[("Детали КОМПАС", "*.m3d")])
        return Path(path) if path else None
    titles = {"repair": "Восстановление связи", "select": "Выбор в дереве КОМПАСа",
              "reload": "Обновление размеров", "confirm": "Сохранение комплекта",
              "recovery": "Восстановление комплекта"}
    if _long_message(payload):
        return _long_question(root, titles[kind], payload)
    return messagebox.askokcancel(titles[kind], payload, parent=root, default="cancel")


def run(request, report, catalog=None):
    root = tk.Tk()
    window = Window(root, request.mode)
    questions = Queue()

    def ask(kind, payload):
        reply = Future()
        questions.put((kind, payload, reply))
        return reply.result()

    def poll():
        if task.done():
            window.finish(task.result())
            return
        try:
            kind, payload, reply = questions.get_nowait()
        except Empty:
            pass
        else:
            try:
                if kind == "form":
                    window.present(payload, reply)
                else:
                    reply.set_result(_question(root, kind, payload))
            except Exception as exc:
                window.reply = None
                reply.set_exception(RuntimeError(f"Не удалось показать окно. {exc}"))
        root.after(60, poll)

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(execute, request, ask, report, catalog)
            root.after(40, poll)
            root.mainloop()
            return int(task.result().code not in ("CREATED", "UPDATED", "UNCHANGED",
                                                   "LINK_REPAIRED", "RECOVERED", "CANCELLED"))
    finally:
        window.clear()
        root.destroy()
        # poll schedules itself. Break its closure cycle on the Tk thread so
        # a subsequent API7 worker cannot finalize this Tcl interpreter.
        del poll
