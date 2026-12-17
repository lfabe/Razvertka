"""V02 by default. V03 must be explicitly enabled in the local build or CLI."""
import argparse
import configparser
from dataclasses import asdict
import json
from pathlib import Path
import time
from uuid import UUID

from razvertka.kompas_v24.session import Launch, SessionError, connect


RUNS = Path(__file__).resolve().parents[2] / "build" / "stage1" / "runs"
MESSAGES = {
    "BUSY": "В этом экземпляре КОМПАСа уже идёт проверка.",
    "WRONG_PROCESS": "Помощник подключился к другому экземпляру КОМПАСа.",
    "WRONG_VERSION": "Требуется КОМПАС-3D v24.",
    "DOCUMENT_CHANGED": "Исходная вкладка закрыта или выбран другой документ.",
    "NOT_PART": "Для изменения выберите деталь.",
    "NO_DOCUMENT": "Для изменения откройте деталь.",
    "READ_ONLY": "Деталь открыта только для чтения.",
    "API_ERROR": "Контекст КОМПАСа недоступен. Подробности в журнале.",
}


def request_from_args(argv=None):
    config = configparser.ConfigParser(interpolation=None)
    config.read(RUNS.parent / "bin" / "Razvertka.ini", encoding="utf-16")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("create", "edit"))
    parser.add_argument("pid", type=int)
    parser.add_argument("main_hwnd", type=int)
    parser.add_argument("frame_hwnd", type=int)
    parser.add_argument("nonce", type=UUID)
    parser.add_argument("reference", type=int)
    parser.add_argument("--probe", default=config.get("worker", "Probe", fallback="V02"))
    parser.add_argument("--case", default=config.get("worker", "Case", fallback="A"))
    args = vars(parser.parse_args(argv))
    probe, case = args.pop("probe"), args.pop("case")
    if probe not in ("V02", "V03") or case not in ("A", "B", "C", "missing", "corrupt"):
        parser.error("Неизвестный режим испытания или образец.")
    return Launch(**args), probe, case


def probe_storage(request, case, report, display):
    from probes.v24.fixture import inspect_saved, prepare

    try:
        with connect(request) as session:
            report("CONNECTED", "V03")
            if request.mode == "create":
                path = prepare(session, RUNS, case)
                report("PREPARED", str(path))
                display(f"V03. Сохраните новую деталь вручную в {path}", False)
            else:
                result = inspect_saved(session.document, RUNS)
                session.assert_current()
                report(result, session.document.PathName)
                display({"VERIFIED": "V03. Подтверждены параметры и шесть операций.",
                         "MISSING": "V03. Нет записи. Изменение запрещено.",
                         "CORRUPT": "V03. Запись повреждена. Изменение запрещено."}[result],
                        result != "VERIFIED")
            return 0
    except Exception as exc:
        code = exc.code if isinstance(exc, SessionError) else "V03_ERROR"
        report(code, str(exc))
        display(MESSAGES.get(code, str(exc)), True)
        return 1


def diagnose(request, report, display):
    """Hold the original identity while the operator can switch tabs."""
    try:
        with connect(request) as session:
            report("CONNECTED")
            name = session.document.Name if session.document is not None else "Без документа"
            display(f"Проверка связи · {name}", False)
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                time.sleep(0.2)
                session.assert_current()
                display(None, False)
            session.assert_current()
            report("OK")
            return 0
    except Exception as exc:
        code = exc.code if isinstance(exc, SessionError) else "API_ERROR"
        report(code, str(exc))
        display(MESSAGES.get(code, code), True)
        return 1


def main():
    import tkinter as tk

    request, probe, case = request_from_args()
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{request.nonce}.jsonl"
    with path.open("x", encoding="utf-8") as log:
        def report(status, detail=""):
            entry = dict(asdict(request), time=time.time(), status=status, detail=detail)
            print(json.dumps(entry, default=str, ensure_ascii=False), file=log, flush=True)

        report("START")
        root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        title = "Создать" if request.mode == "create" else "Изменить"
        label = tk.Label(root, justify="left", padx=18, pady=12, fg="white",
                         font=("Segoe UI", 10), wraplength=420)
        label.pack()

        def display(message, error):
            if message:
                label.configure(text=f"Развёртки · {title}\n{message}",
                                bg="#903331" if error else "#125a79")
                root.geometry("-24+84")
                root.deiconify()
            root.update()

        try:
            if probe == "V03":
                result = probe_storage(request, case, report, display)
            else:
                result = diagnose(request, report, display)
            if result or probe == "V03":
                root.after(6000 if probe == "V03" else 3000, root.quit)
                root.mainloop()
            return result
        finally:
            root.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
