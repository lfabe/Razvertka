"""Update one verified element without replacing or saving its document."""
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from razvertka.catalog import Element, prepare_inputs, application_catalog
from razvertka.kompas_v24 import storage, tree
from razvertka.kompas_v24.session import SessionError
from razvertka.record import Record
from ruled_lap_v24 import WindowsCom

UNDO = 0xE12B  # ksCMEditUndo


class UpdateError(RuntimeError):
    def __init__(self, code, reason):
        self.code = code
        super().__init__(reason)


@dataclass(frozen=True)
class Change:
    inputs: dict
    flat: bool


@dataclass
class BuildContext:
    session: object
    flat: bool
    before: object = None
    mark: object = None
    stack: object = None
    created: object = None
    notice: str = ""
    take_part: object = None

    def create_part(self):
        if self.before is not None or self.created is not None or self.stack is None:
            raise UpdateError("INVALID_REQUEST", "Повторное создание детали запрещено.")
        self.created = self.take_part() if self.take_part is not None else self.session.create_part()
        if self.created is None or self.created is not self.session.document or self.created.PathName:
            raise UpdateError("DOCUMENT_CHANGED", "Не подтверждена новая деталь.")
        self.stack.enter_context(_exclusive(self.session))
        return self.created


@dataclass(frozen=True)
class Snapshot:
    document: object
    reference: int
    record: Record
    tree: "tree.TreeSnapshot" = field(compare=False)
    measurement: object
    element: Element = field(compare=False)
    # Copy scalars now. Live COM wrappers may refer to changed or deleted objects later.
    roles: tuple
    foreign: tuple
    structure: tuple
    notice: str = field(default="", compare=False)
    envelope: object = field(default=None, compare=False)


def capture(session, *, catalog=None) -> Snapshot:
    catalog = catalog or application_catalog()
    session.assert_current()
    doc = session.document
    record = storage.read_record(doc, catalog=catalog)
    if record is None:
        raise UpdateError("MISSING", "Деталь не содержит записи элемента.")
    element = catalog.get(record.element)
    snapshot = element.inspect_tree(doc, record)
    result = _measure(session, record, element, snapshot)
    if storage.read_record(doc, catalog=catalog) != record:
        raise UpdateError("STALE_SNAPSHOT", "Запись изменилась во время измерения.")
    return result


def _measure(session, record, element, snapshot):
    doc = session.document
    roles = tuple(sorted((key, obj.Reference) for key, obj in snapshot.roles.items()))
    foreign = tuple(sorted((f.reference, f.kind, f.excluded) for f in snapshot.foreign))
    structure = (dict(snapshot.types), dict(snapshot.parents), dict(snapshot.excluded),
                 dict(snapshot.node_counts),
                 tuple(sorted((f.reference, f.valid, f.error) for f in snapshot.foreign)),
                 tuple(sorted((f.kind, f.excluded, f.valid, f.error) for f in snapshot.sheet_nodes)))
    measurement = element.measure(BuildContext(session, snapshot.unfolded), snapshot, record)
    session.assert_current()
    return Snapshot(doc, doc.Reference, record, snapshot, measurement, element, roles, foreign, structure)


def _same(a, b):
    x, y = a.measurement, b.measurement
    return (a.document is b.document and a.reference == b.reference and a.record == b.record
            and a.roles == b.roles and a.foreign == b.foreign and a.structure == b.structure
            and x.complete and y.complete and x.unfolded == y.unfolded
            and a.element.same(x, y))


def _unverified(session):
    from .kit_session import Handle
    if isinstance(session, Handle):
        session = session.owner
    session.recovery_unverified = True
    return UpdateError("RECOVERY_UNVERIFIED",
                       "Восстановление не подтверждено. Не сохраняйте деталь. Проверьте модель и запись.")


@contextmanager
def exclusive_input(owner, app):
    """Exactly one input owner; document-local undo is managed separately."""
    if not app.EnableTaskAccess:
        raise UpdateError("BUSY", "Ввод в КОМПАСе уже ограничен.")
    try:
        app.EnableTaskAccess = False
        if app.EnableTaskAccess:
            raise UpdateError("BUSY", "Не удалось ограничить ввод на время изменения.")
        yield
    finally:
        try:
            app.EnableTaskAccess = True
            if not app.EnableTaskAccess:
                raise RuntimeError("Не восстановлен доступ к приложению.")
        except Exception as exc:
            raise _unverified(owner) from exc


@contextmanager
def _exclusive(session):
    from .kit_session import Handle
    session.assert_current()
    doc = session.document
    app = doc.Application
    native = WindowsCom().query(doc, "IKompasDocument3D")
    if native.UndoContainer or not native.EnableUndo:
        raise UpdateError("BUSY", "Завершите текущую операцию и включите историю отмены.")
    access = (session.borrow_input() if isinstance(session, Handle)
              else exclusive_input(session, app))
    with access:
        session.assert_current()
        # Save As can keep the window and the COM object while changing the file.
        expected = getattr(session, "expected_path", None)
        if expected is not None and Path(doc.PathName).resolve() != expected:
            raise UpdateError("STALE_SNAPSHOT", "Путь к документу изменился. Повторите проверку.")
        yield app, native


def _check_result(before, result, candidate, request, params, roles):
    m = result.measurement
    if (result.document is not before.document or result.reference != before.reference
            or result.record != candidate or result.roles != roles
            or result.foreign != before.foreign or not m.complete or m.changes
            or m.unfolded != request.flat or not result.element.matches(m, params)):
        raise RuntimeError("Контрольное чтение не подтвердило результат изменения.")


def apply_edit(session, before: Snapshot, request, *, catalog=None) -> Snapshot:
    try:
        return _apply(session, before, request, catalog or application_catalog())
    except SessionError as exc:
        if exc.code != "DOCUMENT_CHANGED":
            raise
        raise UpdateError("STALE_SNAPSHOT", "Изменилась активная деталь.") from exc


def _prepare_change(before, request, catalog):
    if not before.measurement.complete:
        raise UpdateError("INCOMPLETE", "Получены не все размеры. Проверьте геометрию элемента.")
    try:
        element = catalog.get(before.record.element)
        params = prepare_inputs(element, request.inputs, request.flat)
        candidate = replace(before.record, revision=before.record.revision + 1,
                            input=params.input, seam=params.seam, sheet=params.sheet)
        candidate.validate(catalog)
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise UpdateError("INVALID_INPUT", str(exc)) from exc
    return element, params, candidate


def _unchanged(current, candidate, request):
    return (replace(candidate, revision=current.record.revision) == current.record
            and not current.measurement.changes and current.measurement.unfolded == request.flat)


def _build_change(context, element, params, candidate, *, keep_ids=False):
    current = context.before
    roles = element.build(context, params, dict(current.tree.roles))
    context.session.assert_current()
    element.verify(context, roles, params)
    refs = tuple(sorted((key, obj.Reference) for key, obj in roles.items()))
    if keep_ids:
        if refs != current.roles or storage.feature_ids(current.document, roles) != candidate.features:
            raise RuntimeError("Изменились ссылки на операции связанной детали.")
    elif refs != current.roles:
        candidate = replace(candidate, features=storage.feature_ids(current.document, roles))
    return candidate, roles, refs


def _apply(session, before, request, catalog):
    if getattr(session, "recovery_unverified", False) is True:
        raise _unverified(session)
    element, params, candidate = _prepare_change(before, request, catalog)

    session.assert_current()
    if session.document is not before.document:
        raise UpdateError("STALE_SNAPSHOT", "Изменилась активная деталь.")
    with _exclusive(session) as (app, native):
        current = capture(session, catalog=catalog)
        if not _same(before, current):
            raise UpdateError("STALE_SNAPSHOT", "Деталь изменилась. Повторите чтение размеров.")
        if _unchanged(current, candidate, request):
            return current
        with _undo_group(session, app, native, current.record,
                         lambda: _same(current, capture(session, catalog=catalog)), catalog) as mark:
            context = BuildContext(session, request.flat, current, mark)
            candidate, roles, refs = _build_change(context, element, params, candidate)
            session.assert_current()
            if not native.UndoContainer or app.EnableTaskAccess:
                raise RuntimeError("Не подтверждена группа изменений.")
            storage.write_record(current.document, candidate, catalog=catalog)
            # v24 redo can otherwise restore geometry without AddVariable or Note.
            if "profile" in roles:
                tree.snapshot_profile(roles["profile"], WindowsCom().query)
            result = capture(session, catalog=catalog)
            _check_result(current, result, candidate, request, params, refs)
            # Closing the sketch clears the selection made by a rebuild.
            tree.highlight_issues(result.document, result.tree)
        return replace(result, notice=context.notice) if context.notice else result


def repair_record(session, old, candidate):
    """The original role may be broken, so verify the old record without resolving it."""
    if getattr(session, "recovery_unverified", False) is True:
        raise _unverified(session)
    session.assert_current()
    doc = session.document
    with _exclusive(session) as (app, native):
        def unchanged():
            return storage.read_record(doc) == old

        if not unchanged():
            raise UpdateError("STALE_SNAPSHOT", "Перед восстановлением связи запись изменилась.")
        with _undo_group(session, app, native, old, unchanged) as mark:
            tree.anchor_repair(doc, candidate, WindowsCom().query)
            mark()
            session.assert_current()
            storage.write_record(doc, candidate)
            tree.anchor_repair(doc, candidate, WindowsCom().query)
            tree.inspect_tree(doc, candidate)


@contextmanager
def _undo_group(session, app, native, old, restored, catalog=None, *, read_back=None):
    session.assert_current()
    if native.UndoContainer or not native.EnableUndo or app.EnableTaskAccess:
        raise UpdateError("BUSY", "Не подтверждены условия безопасного изменения.")

    written = False
    closed_own_group = False

    def mark():
        nonlocal written
        written = True

    try:
        native.UndoContainer = True
        try:
            if not native.UndoContainer:
                raise RuntimeError("Не открыта группа изменений.")
            yield mark
            session.assert_current()
            if not written:
                raise RuntimeError("Не подтверждена запись в группу изменений.")
        finally:
            owned = native.UndoContainer and native.EnableUndo and not app.EnableTaskAccess
            native.UndoContainer = False
            closed_own_group = owned and not native.UndoContainer
        if not closed_own_group:
            raise RuntimeError("Не подтверждено закрытие группы изменений.")
    except Exception as failure:
        try:
            session.assert_current()
            if (not closed_own_group or native.UndoContainer or not native.EnableUndo
                    or app.EnableTaskAccess):
                raise RuntimeError("Утрачены условия безопасной отмены.")
            if written:
                if not app.IsKompasCommandEnable(UNDO):
                    raise RuntimeError("КОМПАС отказал в отмене.")
                # v24 returns False even after a successful synchronous undo.
                # Never retry it. Verify redo availability and the full snapshot below.
                session.assert_current()
                app.ExecuteKompasCommand(UNDO, False)
                session.assert_current()
                if not app.IsKompasCommandEnable(UNDO + 1):
                    raise RuntimeError("Не подтверждён переход к повтору.")
                actual = (read_back() if read_back is not None
                          else storage.read_record(session.document, catalog=catalog))
                if actual != old:
                    raise RuntimeError("Отмена не восстановила исходную запись.")
            if not restored():
                raise RuntimeError("После отмены исходная деталь не подтверждена.")
        except Exception as recovery:
            raise _unverified(session) from recovery
        raise UpdateError("RECOVERED", f"Изменение отменено. Исходная деталь проверена. {failure}") from failure
