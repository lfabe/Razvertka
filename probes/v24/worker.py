"""Entry point for the interactive plugin and explicit diagnostic runs."""
import argparse
import configparser
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import time
from uuid import UUID

from razvertka import workflow
from razvertka.kompas_v24.session import Launch, SessionError, connect
from razvertka.kompas_v24 import storage, tree
from razvertka.elements.cone_02.adapter import EditRequest
from razvertka.kompas_v24.update import UpdateError, apply_edit
from razvertka.record import RecordError


RUNS = Path(__file__).resolve().parents[2] / "build" / "stage1" / "runs"
# V07 verified on v24.0.7.2919. V06 remains restricted to marked test copies.
UPDATES_VERIFIED = True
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


@dataclass(frozen=True)
class Trial:
    case: str
    instance: str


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
    interactive = config.get("worker", "Mode", fallback="") == "interactive"
    default = "interactive" if interactive else "V02"
    parser.add_argument("--probe", default=config.get("worker", "Probe", fallback=default))
    parser.add_argument("--case", default=config.get("worker", "Case", fallback=None))
    parser.add_argument("--trial", default=config.get("worker", "Trial", fallback=""))
    args = vars(parser.parse_args(argv))
    probe, case = args.pop("probe"), args.pop("case")
    trial = args.pop("trial")
    if probe == "interactive":
        return Launch(**args), probe, None
    if probe == "V08":
        if case not in ("A", "B", "C") or (args["mode"] == "edit" and not trial):
            parser.error("Для V08 укажите образец A, B или C, для изменения также UUID запуска.")
        return Launch(**args), probe, Trial(case, trial)
    if case is None:
        case = "A"
    if probe == "V06":
        if args["mode"] != "edit" or case not in ("A", "B", "C"):
            parser.error("Для V06 требуется команда изменения и образец A, B или C.")
    elif probe not in ("V02", "V03", "V04", "V05") or case not in ("A", "B", "C", "missing", "corrupt"):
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
            raise tree.GuardError(missing.code, missing.reason +
                                  " Для ручного выбора операции включите испытание V04.") from missing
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
    from razvertka.elements.cone_02.reader import measure_cone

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


def probe_update(session, case, report, display):
    if not UPDATES_VERIFIED:
        raise UpdateError("UPDATE_DISABLED", "Изменение отключено до подтверждения штатной отмены и повтора V07.")
    session.assert_current()
    doc = session.document
    path = Path(doc.PathName).resolve()
    record = storage.read_record(doc)
    if (record is None or path.parent.parent != RUNS.resolve() or not path.is_file()
            or path.parent.name != "V06-" + record.instance or path.suffix.lower() != ".m3d"):
        raise UpdateError("NOT_TRIAL", "Для V06 нужна отдельная испытательная копия.")
    _guarded_edit(session, path, record, case, report, display, "V06")


def probe_workflow(session, mode, trial, report, display, ask=None):
    from probes.v24.fixture import CASES

    session.assert_current()
    if mode == "create":
        folder = RUNS / ("V08-" + str(session.request.nonce))
        folder.mkdir()
        inputs = EditRequest(*CASES[trial.case], flat=False).inputs
        result = workflow.create(session, "cone.02", inputs, False)
        path = folder / "trial.m3d"
        report("CREATED", dict(instance=result.record.instance, path=str(path),
                               measurement=asdict(result.measurement)))
        display(f"V08 · Сохраните новую деталь вручную в {path}", False)
        return

    doc = session.document
    path = Path(doc.PathName).resolve()
    record = storage.read_record(doc)
    if (not UPDATES_VERIFIED or record is None or record.instance != trial.instance
            or path != RUNS.resolve() / ("V08-" + record.instance) / "trial.m3d"
            or not path.is_file()):
        raise UpdateError("NOT_TRIAL", "Для V08 откройте trial.m3d выбранного испытания.")
    _guarded_edit(session, path, record, trial.case, report, display, "V08", ask)


@contextmanager
def _trial_write(marker):
    marker.touch(exist_ok=False)
    try:
        yield
    except UpdateError as exc:
        if exc.code != "RECOVERY_UNVERIFIED":
            marker.unlink()
        raise
    except Exception:
        # Selection and COM queries can fail before the first write. The undo
        # group converts any unverified rollback to UpdateError above. A process
        # crash still leaves the marker in place.
        marker.unlink()
        raise
    marker.unlink()


def _guarded_edit(session, path, record, case, report, display, probe, ask=None):
    from probes.v24.fixture import CASES

    doc = session.document
    marker = path.with_suffix(".in-progress")
    if marker.exists():
        raise UpdateError("RECOVERY_UNVERIFIED", "Предыдущее изменение не подтверждено. Проверьте деталь.")
    session.expected_path = path

    def check_path():
        session.assert_current()
        if Path(doc.PathName).resolve() != path:
            raise UpdateError("STALE_SNAPSHOT", "Путь к документу изменился. Повторите проверку.")

    try:
        before = workflow.inspect(session)
    except tree.MissingRole:
        if ask is None:
            raise

        def confirm(prompt):
            answer = ask(prompt)
            check_path()
            return answer

        check_path()
        with _trial_write(marker):
            inspect_edit(session, record, report, display, confirm)
        # Repair is its own undo step. Require a new command to change dimensions.
        return
    request = EditRequest(*CASES[case], flat=before.measurement.unfolded)
    check_path()
    if before.record != record:
        raise UpdateError("STALE_SNAPSHOT", "Документ изменился. Повторите проверку.")
    with _trial_write(marker):
        if probe == "V08":
            result = workflow.edit(session, before, request.inputs, request.flat)
        else:
            result = apply_edit(session, before, request)
    issues = result.tree.issues
    report("UPDATED", dict(revision=result.record.revision, measurement=asdict(result.measurement),
                           issues=[(x.reference, x.error) for x in issues]))
    message = [f"{probe} · Ревизия {result.record.revision}. Файл не сохранён."]
    for x in issues:
        reason = "объекты не пересекаются (32)" if x.error == 32 else f"ошибка КОМПАСа {x.error}"
        message.append(f"«{x.name}» — {reason}")
    display("\n".join(message), bool(issues))


def diagnose(request, report, display, probe="V02", ask=None, case="A"):
    """Hold the original identity while the operator can switch tabs."""
    try:
        with connect(request) as session:
            report("CONNECTED")
            if probe == "V08":
                probe_workflow(session, request.mode, case, report, display, ask)
                return 0
            name = session.document.Name if session.document is not None else "Без документа"
            display(f"Проверка связи · {name}", False)
            deadline = time.monotonic() + (0 if probe in ("V04", "V05", "V06") else 4)
            while time.monotonic() < deadline:
                time.sleep(0.2)
                session.assert_current()
                display(None, False)
            session.assert_current()
            if request.mode == "edit":
                if probe == "V06":
                    probe_update(session, case, report, display)
                    return 0
                record = storage.read_record(session.document)
                if probe == "V05":
                    probe_dimensions(session, record, report, display)
                    return 0
                if record is not None or probe == "V04":
                    inspect_edit(session, record, report, display, ask if probe == "V04" else None)
                    return 0
            report("OK")
            return 0
    except (tree.GuardError, RecordError, storage.StorageError, UpdateError) as exc:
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
        if probe == "interactive":
            from razvertka.ui.window import run
            return run(request, report)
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
                result = diagnose(request, report, display, probe, ask, case)
            if result or last_status != "OK":
                root.after(6000, root.quit)
                root.mainloop()
            return result
        finally:
            root.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
