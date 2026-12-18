"""V06/V07: update one verified cone without replacing or saving its document."""
from contextlib import contextmanager
from dataclasses import dataclass, field, replace

from probes.v24 import cone_edit
from probes.v24.cone_reader import Measurement, TOL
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
class EditRequest:
    basis: str
    D: float
    d: float
    H: float
    s: float
    L: float
    flat: bool

    def next_record(self, old):
        candidate = replace(old, revision=old.revision + 1,
                            input=dict(basis=self.basis, D=self.D, d=self.d, H=self.H, s=self.s),
                            seam=dict(old.seam, width=self.L))
        candidate.validate()
        if type(self.flat) is not bool:
            raise ValueError("Не задано состояние развёртки.")
        return candidate


@dataclass(frozen=True)
class Snapshot:
    document: object
    reference: int
    record: Record
    tree: "tree.TreeSnapshot" = field(compare=False)
    measurement: Measurement
    # Copy scalars now. Live COM wrappers may refer to changed or deleted objects later.
    roles: tuple
    foreign: tuple
    structure: tuple


def capture(session) -> Snapshot:
    session.assert_current()
    doc = session.document
    record = storage.read_record(doc)
    snapshot = tree.inspect_tree(doc, record)
    roles = tuple(sorted((key, obj.Reference) for key, obj in snapshot.roles.items()))
    foreign = tuple(sorted((f.reference, f.kind, f.excluded) for f in snapshot.foreign))
    structure = (dict(snapshot.types), dict(snapshot.parents), dict(snapshot.excluded),
                 dict(snapshot.node_counts),
                 tuple(sorted((f.reference, f.valid, f.error) for f in snapshot.foreign)),
                 tuple(sorted((f.kind, f.excluded, f.valid, f.error) for f in snapshot.sheet_nodes)))
    measurement = cone_edit.measure_cone(doc, snapshot, record)
    session.assert_current()
    if storage.read_record(doc) != record:
        raise UpdateError("STALE_SNAPSHOT", "Запись изменилась во время измерения.")
    return Snapshot(doc, doc.Reference, record, snapshot, measurement, roles, foreign, structure)


def _same(a, b):
    x, y = a.measurement, b.measurement
    return (a.document is b.document and a.reference == b.reference and a.record == b.record
            and a.roles == b.roles and a.foreign == b.foreign and a.structure == b.structure
            and x.complete and y.complete and x.basis == y.basis and x.unfolded == y.unfolded
            and all(abs(getattr(x, k) - getattr(y, k)) <= TOL for k in ("D", "d", "H", "s", "L")))


def _unverified(session):
    session.recovery_unverified = True
    return UpdateError("RECOVERY_UNVERIFIED",
                       "Восстановление не подтверждено. Не сохраняйте деталь. Проверьте модель и запись.")


@contextmanager
def _exclusive(session):
    doc = session.document
    app = doc.Application
    native = WindowsCom().query(doc, "IKompasDocument3D")
    if not app.EnableTaskAccess or native.UndoContainer or not native.EnableUndo:
        raise UpdateError("BUSY", "Завершите текущую операцию и включите историю отмены.")
    try:
        app.EnableTaskAccess = False
        if app.EnableTaskAccess:
            raise UpdateError("BUSY", "Не удалось ограничить ввод на время изменения.")
        yield app, native
    finally:
        try:
            app.EnableTaskAccess = True
            if not app.EnableTaskAccess:
                raise RuntimeError("Не восстановлен доступ к приложению.")
        except Exception as exc:
            raise _unverified(session) from exc


def _check_result(before, result, candidate, request):
    m = result.measurement
    if (result.document is not before.document or result.reference != before.reference
            or result.record != candidate or result.roles != before.roles
            or result.foreign != before.foreign or not m.complete or m.changes
            or m.basis != request.basis or m.unfolded != request.flat
            or any(abs(getattr(m, k) - getattr(request, k)) > TOL for k in ("D", "d", "H", "s", "L"))):
        raise RuntimeError("Контрольное чтение не подтвердило результат изменения.")


def apply_edit(session, before: Snapshot, request: EditRequest) -> Snapshot:
    try:
        return _apply(session, before, request)
    except SessionError as exc:
        if exc.code != "DOCUMENT_CHANGED":
            raise
        raise UpdateError("STALE_SNAPSHOT", "Изменилась активная деталь.") from exc


def _apply(session, before, request):
    if getattr(session, "recovery_unverified", False) is True:
        raise _unverified(session)
    if not before.measurement.complete:
        raise UpdateError("INCOMPLETE", "Получены не все размеры. Проверьте геометрию конуса.")
    try:
        candidate = request.next_record(before.record)
        params = candidate.parameters()
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise UpdateError("INVALID_INPUT", str(exc)) from exc

    session.assert_current()
    if session.document is not before.document:
        raise UpdateError("STALE_SNAPSHOT", "Изменилась активная деталь.")
    with _exclusive(session) as (app, native):
        current = capture(session)
        if not _same(before, current):
            raise UpdateError("STALE_SNAPSHOT", "Деталь изменилась. Повторите чтение размеров.")
        if (replace(candidate, revision=current.record.revision) == current.record
                and not current.measurement.changes and current.measurement.unfolded == request.flat):
            return current
        with _undo_group(session, app, native, current.record,
                         lambda: _same(current, capture(session))) as mark:
            cone_edit.change(session, current, params, request.flat, mark)
            session.assert_current()
            if not native.UndoContainer or app.EnableTaskAccess:
                raise RuntimeError("Не подтверждена группа изменений.")
            storage.write_record(current.document, candidate)
            result = capture(session)
            _check_result(current, result, candidate, request)
        return result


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
        profile = storage.resolve_roles(doc, candidate)["profile"]
        sketch = WindowsCom().query(profile, "ISketch")
        with _undo_group(session, app, native, old, unchanged) as mark:
            # On v24 neither AddVariable nor Note alone creates an undo step.
            # Closing the unchanged profile records a full model snapshot (V07).
            if sketch.BeginEdit() is None or not sketch.EndEdit():
                raise RuntimeError("Не удалось зафиксировать исходное состояние эскиза.")
            mark()
            session.assert_current()
            storage.write_record(doc, candidate)
            tree.inspect_tree(doc, candidate)


@contextmanager
def _undo_group(session, app, native, old, restored):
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
                app.ExecuteKompasCommand(UNDO, False)
                session.assert_current()
                if not app.IsKompasCommandEnable(UNDO + 1):
                    raise RuntimeError("Не подтверждён переход к повтору.")
                if storage.read_record(session.document) != old:
                    raise RuntimeError("Отмена не восстановила исходную запись.")
            if not restored():
                raise RuntimeError("После отмены исходная деталь не подтверждена.")
        except Exception as recovery:
            raise _unverified(session) from recovery
        raise UpdateError("RECOVERED", f"Изменение отменено. Исходная деталь проверена. {failure}") from failure
