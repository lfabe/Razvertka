"""V02 connection, V03 samples, V04 tree and link recovery, V05 live dimensions."""
import argparse
import configparser
from dataclasses import asdict
import json
from pathlib import Path
import time
from uuid import UUID

from razvertka.kompas_v24.session import Launch, SessionError, connect
from razvertka.kompas_v24 import storage, tree
from razvertka.record import RecordError


RUNS = Path(__file__).resolve().parents[2] / "build" / "stage1" / "runs"
MESSAGES = {
    "BUSY": "В этом экземпляре КОМПАСа уже идёт проверка.",
    "WRONG_PROCESS": "Помощник подключился к другому экземпляру КОМПАСа.",
    "WRONG_VERSION": "Требуется КОМПАС-3D v24.",
    "DOCUMENT_CHANGED": "Откройте нужную деталь и повторите команду на её вкладке.",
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
    if probe not in ("V02", "V03", "V04", "V05") or case not in ("A", "B", "C", "missing", "corrupt"):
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


def inspect_edit(session, record, report, display, ask):
    from probes.v24.fixture import tree_report

    session.assert_current()
    try:
        snapshot = tree.inspect_tree(session.document, record)
    except tree.MissingRole as missing:
        report(missing.code, missing.role)
        if ask is None:
            raise
        if not ask(f"{missing.reason}\nВыберите соответствующую операцию в дереве "
                   "исходной детали и нажмите ОК для проверки выбора."):
            report("CANCELLED")
            display("Восстановление связи отменено.", False)
            return
        record = tree.repair_link(session, record, missing.role, ask)
        if record is None:
            report("CANCELLED")
            display("Восстановление связи отменено.", False)
            return
        report("LINK_REPAIRED", record.revision)
        session.assert_current()
        snapshot = tree.inspect_tree(session.document, record)

    session.assert_current()
    report("TREE", tree_report(snapshot))
    if snapshot.issues:
        tree.highlight_issues(session.document, snapshot)
        lines = []
        for x in snapshot.issues[:4]:
            reason = f"код КОМПАСа {x.error}" if x.error else "ошибка построения"
            if x.error == 32:
                reason = "объекты не пересекаются (32)"
            lines.append(f"«{x.name}» — {reason}")
        display("Проверьте операции в дереве.\n" + "\n".join(lines), True)
        report("FEATURE_ERRORS", len(snapshot.issues))
    else:
        display(f"Связи конуса подтверждены. Сторонних узлов — {len(snapshot.foreign)}.", False)
        report("VERIFIED")


def probe_dimensions(session, record, report, display):
    from probes.v24.cone_reader import measure_cone

    session.assert_current()
    snapshot = tree.inspect_tree(session.document, record)
    session.assert_current()
    result = measure_cone(session.document, snapshot, record)
    session.assert_current()
    report("MEASURED" if result.complete else "PARTIAL", asdict(result))
    basis = "внутренние" if result.basis == "inner" else "наружные"
    state = "развёртка" if result.unfolded else "согнутая деталь"
    lines = [f"V05 · {state} · {basis} диаметры"]
    for field in ("D", "d", "H", "s", "L"):
        value = getattr(result, field)
        if value is None:
            lines.append(f"{field} — не определено")
            continue
        number = f"{value:.3f}".rstrip("0").rstrip(".")
        line = f"{field} = {number} мм"
        if field in result.changes:
            line += f" (было {result.changes[field][0]:g} мм)"
        lines.append(line)
    if not result.complete:
        lines.extend(dict.fromkeys(result.errors.values()))
        lines.append("Применение недоступно.")
    display("\n".join(lines), not result.complete)


def diagnose(request, report, display, probe="V02", ask=None):
    """Hold the original identity while the operator can switch tabs."""
    try:
        with connect(request) as session:
            report("CONNECTED")
            name = session.document.Name if session.document is not None else "Без документа"
            display(f"Проверка связи · {name}", False)
            deadline = time.monotonic() + (0 if probe in ("V04", "V05") else 4)
            while time.monotonic() < deadline:
                time.sleep(0.2)
                session.assert_current()
                display(None, False)
            session.assert_current()
            if request.mode == "edit":
                record = storage.read_record(session.document)
                if probe == "V05":
                    probe_dimensions(session, record, report, display)
                    return 0
                if record is not None or probe == "V04":
                    inspect_edit(session, record, report, display, ask)
                    return 0
            report("OK")
            return 0
    except (tree.GuardError, RecordError, storage.StorageError) as exc:
        report(getattr(exc, "code", "UNVERIFIED_TREE"), str(exc))
        display(str(exc), True)
        return 1
    except Exception as exc:
        code = exc.code if isinstance(exc, SessionError) else "API_ERROR"
        report(code, str(exc))
        display(MESSAGES.get(code, code), True)
        return 1


def main():
    import tkinter as tk
    from tkinter import messagebox

    request, probe, case = request_from_args()
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{request.nonce}.jsonl"
    with path.open("x", encoding="utf-8") as log:
        last_status = None

        def report(status, detail=""):
            nonlocal last_status
            last_status = status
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

        def ask(text):
            root.withdraw()
            return messagebox.askokcancel("Развёртки · Восстановление связи", text,
                                          default=messagebox.CANCEL, parent=root)

        try:
            if probe == "V03":
                result = probe_storage(request, case, report, display)
            else:
                result = diagnose(request, report, display, probe, ask)
            if result or last_status != "OK":
                root.after(6000, root.quit)
                root.mainloop()
            return result
        finally:
            root.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
