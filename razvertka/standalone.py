"""Entry point for the packaged interactive worker. No diagnostic INI or probes."""
import json
import os
from pathlib import Path
import sys
import time
from uuid import UUID

from razvertka.kompas_v24.session import Launch


def data_dir(profile=None):
    return (profile or Path(os.environ["LOCALAPPDATA"])) / "Razvertka" / "v24"


def parse_launch(args):
    mode, pid, main, frame, nonce, reference = args
    if mode not in ("create", "edit"):
        raise ValueError("Неизвестная команда")
    return Launch(mode, int(pid), int(main), int(frame), UUID(nonce), int(reference))


def main(args):
    if getattr(sys, "frozen", False):
        # Generate API7 wrappers from the registered type library in this
        # process's private extraction folder, before importing the COM client.
        import win32com
        cache = str(Path(sys._MEIPASS) / "gen_py")
        win32com.__gen_path__ = cache
        win32com.gen_py.__path__ = [cache]

    from razvertka.ui.window import run
    if args == ["--self-test"]:
        import tkinter as tk
        import win32event
        import win32process
        from ruled_lap_v24 import WindowsCom
        from razvertka.catalog import application_catalog
        root = tk.Tk()
        root.withdraw()
        try:
            WindowsCom().api.IApplication
            for element in application_catalog().list_ready():
                element.form()
        finally:
            root.destroy()
        return 0

    if not args:
        from tkinter import messagebox
        messagebox.showinfo("Развёртки с нахлёстом", "Подключите Razvertka.rtw в КОМПАС‑3D v24 "
                            "и выберите команду «Создать» или «Изменить».")
        return 0
    request = parse_launch(args)
    logs = data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / f"{request.nonce}.jsonl").open("x", encoding="utf-8") as log:
        def report(status, detail=""):
            entry = dict(nonce=str(request.nonce), mode=request.mode, time=time.time(),
                         status=status, detail=detail)
            print(json.dumps(entry, ensure_ascii=False), file=log, flush=True)

        report("START")
        return run(request, report)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception:
        if sys.argv[1:] != ["--self-test"]:
            raise
        import traceback
        data_dir().mkdir(exist_ok=True, parents=True)
        (data_dir() / "self-test.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
