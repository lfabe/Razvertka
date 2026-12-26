"""Interactive commands. All document access stays on the thread that connects."""
from dataclasses import dataclass
from pathlib import Path

from razvertka import workflow
from razvertka.catalog import application_catalog, prepare_inputs
from razvertka.composite.model import KitError
from razvertka.kompas_v24 import tree, storage
from razvertka.kompas_v24.session import connect, SessionError
from razvertka.kompas_v24.update import UpdateError
from razvertka.record import RecordError


@dataclass(frozen=True)
class Prompt:
    pages: tuple
    edit: bool = False
    document: str = ""
    flat: bool = False


@dataclass(frozen=True)
class Result:
    code: str
    message: str = ""
    warning: bool = False
    paths: tuple[Path, ...] = ()


CANCELLED = Result("CANCELLED")
SESSION_ERRORS = {
    "BUSY": "В КОМПАСе уже открыта команда развёрток. Завершите её и повторите вызов.",
    "NOT_PART": "Выберите вкладку детали. В сборке изменить конус нельзя.",
    "NO_DOCUMENT": "Откройте деталь, созданную плагином «Развёртки с нахлёстом».",
    "READ_ONLY": "Деталь доступна только для чтения.",
    "UNSAVED": "Сохраните изменённые документы комплекта вручную и повторите команду.",
    "UNVERIFIED_LINK": "Проверьте принадлежность звеньев сборке и пути к исходным файлам.",
    "WRONG_PROCESS": "Не удалось подтвердить экземпляр КОМПАСа.",
    "WRONG_VERSION": "Для работы требуется КОМПАС‑3D v24.",
    "DOCUMENT_CHANGED": "Активный документ или путь изменился. Повторите команду на нужной вкладке.",
}


def _success(result, before):
    if before is not None and before.record == result.record:
        return Result("UNCHANGED", "Размеры и состояние развёртки не изменились.")
    code = "UPDATED" if before else "CREATED"
    message = "Деталь перестроена." if before else "Деталь создана."
    lines = [message + " Сохраните её в КОМПАСе."]
    if getattr(result, "notice", ""):
        lines.append(result.notice)
    for issue in result.tree.issues:
        reason = "объекты не пересекаются (32)" if issue.error == 32 else f"код КОМПАСа {issue.error}"
        lines.append(f"«{issue.name}» — {reason}")
    return Result(code, "\n".join(lines), bool(result.tree.issues))


def _command(session, mode, ask, catalog=None):
    editing = mode == "edit"
    registry = catalog or application_catalog()
    doc = session.document
    path = doc.PathName if editing else None
    if editing:
        # An unsaved document has an empty PathName. Bind that state as well.
        session.expected_path = Path(path).resolve()
        if registry.has_composites:
            from razvertka.composite.commands import route_edit
            result = route_edit(session, registry, ask)
            if result is not None:
                return result

    def confirm_current():
        session.assert_current()
        if editing and doc.PathName != path:
            raise SessionError("DOCUMENT_CHANGED")

    def checked_ask(kind, text):
        accepted = ask(kind, text)
        confirm_current()
        return accepted

    def confirm(text):
        return checked_ask("repair", text)

    while True:
        confirm_current()
        before = None
        if editing:
            try:
                before = workflow.inspect(session)
            except tree.MissingRole as missing:
                record = storage.read_record(doc)
                if not confirm(f"{missing.reason}\nВыберите соответствующую операцию в дереве "
                               "КОМПАСа и нажмите ОК для проверки."):
                    return CANCELLED
                repaired = tree.repair_link(session, record, missing.role, confirm)
                if repaired is None:
                    return CANCELLED
                return Result("LINK_REPAIRED", "Связь восстановлена. Для изменения размеров "
                              "вызовите «Изменить» ещё раз.")
            page = before.element.form(before.measurement)
            prompt = Prompt((page,), True, doc.Name, before.measurement.unfolded)
        else:
            prompt = Prompt(tuple(element.form() for element in registry.list_ready()))
        confirm_current()
        answer = ask("form", prompt)
        if answer is None:
            return CANCELLED
        confirm_current()
        if not isinstance(answer, tuple) or len(answer) not in (3, 4):
            return Result("INVALID_INPUT", "Неверный ответ формы.", True)
        key, inputs, flat, *outputs = answer
        if editing and not page.complete:
            return Result("INCOMPLETE", page.notice, True)
        if editing and key != before.record.element:
            return Result("INVALID_INPUT", "При изменении нельзя заменить тип детали.", True)
        try:
            element = registry.for_command(key)
            if registry.kind(key) == "composite":
                from razvertka.composite.commands import backend_for, kit_result, run_kit
                if editing or flat is not False or outputs:
                    raise ValueError("Недопустимый режим комплекта.")
                return kit_result(run_kit(backend_for(session), element, None, inputs, checked_ask))
            params = prepare_inputs(element, inputs, flat)
            if outputs and (len(outputs) != 1 or not hasattr(element, "export")):
                raise ValueError("Для элемента не поддерживается отдельный вывод.")
        except (KeyError, ValueError, TypeError, ArithmeticError) as exc:
            return Result("INVALID_INPUT", str(exc), True)

        if editing:
            try:
                result = workflow.edit(session, before, inputs, flat)
            except UpdateError as exc:
                if exc.code != "STALE_SNAPSHOT":
                    raise
                confirm_current()
                if ask("reload", "Деталь изменилась во время ввода. Перечитать размеры из модели?"):
                    continue
                return CANCELLED
        else:
            result = workflow.create(session, key, inputs, flat)
        success = _success(result, before)
        if not outputs:
            return success
        # Export only after the model transaction is complete, including on unchanged edits.
        try:
            session.assert_current()
            folder = element.export(session, params.geometry, *outputs[0])
        except Exception as exc:
            return Result("EXPORT_FAILED", success.message +
                          f"\nНе удалось вывести все файлы развёртки. {exc}", True)
        return Result(success.code, success.message + f"\nРазвёртка сохранена в {folder}", success.warning)


def execute(request, ask, report, catalog=None):
    try:
        registry = catalog or application_catalog()
        with connect(request, interactive=registry.has_composites) as session:
            report("CONNECTED")
            result = _command(session, request.mode, ask, registry)
    except SessionError as exc:
        result = Result(exc.code, exc.detail or SESSION_ERRORS.get(
            exc.code, "Не удалось подтвердить сеанс КОМПАСа."), True)
    except (KitError, UpdateError, tree.GuardError, storage.StorageError, RecordError) as exc:
        result = Result(getattr(exc, "code", "INVALID_RECORD"), str(exc), True)
    except Exception as exc:
        result = Result("API_ERROR", f"Не удалось завершить команду. {exc}", True)
    report(result.code, "\n".join((result.message, *map(str, result.paths))))
    return result
