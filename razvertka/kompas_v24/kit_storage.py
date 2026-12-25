"""Schema 2 in the top component of an assembly or a linked sheet-metal part."""
from contextlib import ExitStack
from dataclasses import replace
import json
from uuid import uuid4

from razvertka import workflow
from razvertka.catalog import application_catalog, prepare_inputs
from razvertka.composite.model import Member
from razvertka.composite.records import Child, Root, dump, load
from razvertka.record import Record
from . import storage, tree, update
from .kit_session import Handle
from .session import ASSEMBLY, PART
from .storage import StorageError


def _require(ok, message):
    if not ok:
        raise StorageError(message)


def _context(doc):
    if doc.DocumentType == PART:
        top, _ = storage._context(doc)
    elif doc.DocumentType == ASSEMBLY:
        top, _ = storage._model_context(doc)
    else:
        raise StorageError("Ожидалась деталь или сборка.")
    group = doc.UserDataStoragesMng.Item(top)
    store = group.Item(storage.NAME) if group is not None else None
    return top, group, store


def _check_kind(doc, value):
    _require((doc.DocumentType == PART and isinstance(value, Child)) or
             (doc.DocumentType == ASSEMBLY and isinstance(value, Root)),
             "Тип документа не соответствует записи комплекта.")


def _initial(value):
    local = ([value.record.revision] if isinstance(value, Child)
             else [link.revision for link in value.links])
    _require(value.revision == 1 and all(n == 1 for n in local),
             "Первичная запись комплекта должна иметь ревизию 1.")


def _transition(old, new, *, consecutive):
    steps = new.revision - old.revision
    _require(type(old) is type(new) and steps > 0 and (not consecutive or steps == 1),
             "Неверная общая ревизия комплекта.")
    if isinstance(old, Child):
        a, b = old.record, new.record
        _require(old.parent == new.parent and old.role == new.role
                 and old.root_file.casefold() == new.root_file.casefold()
                 and (a.instance, a.element, a.algorithm) == (b.instance, b.element, b.algorithm),
                 "Изменилась принадлежность звена.")
        _require(a == b or 0 < b.revision - a.revision <= steps,
                 "Неверная локальная ревизия звена.")
    else:
        _require((old.instance, old.key, old.algorithm) == (new.instance, new.key, new.algorithm),
                 "Изменился экземпляр или тип сборки.")
        links = {link.role: link for link in old.links}
        for link in new.links:
            previous = links.get(link.role)
            _require(previous is not None and previous.instance == link.instance
                     and previous.key == link.key and previous.file.casefold() == link.file.casefold()
                     and 0 <= link.revision - previous.revision <= steps,
                     f"Изменилось звено сборки или его ревизия: {link.role}")


def _current(doc, top, store):
    if store is None:
        _require(storage._revision_variable(top) is None,
                 "Есть RZVrevision без исходной записи комплекта.")
        return None, None
    raw = storage._raw(store)
    try:
        header = json.loads(raw)
    except (ValueError, TypeError, RecursionError) as exc:
        raise StorageError("Повреждена запись документа.") from exc
    if doc.DocumentType == PART and isinstance(header, dict) and header.get('schema') == 1:
        # Route only a fully verified standalone record back to the original reader.
        storage._current(top, raw)
        return None, None
    base = load(raw)
    _check_kind(doc, base)
    _initial(base)
    variable = storage._revision_variable(top)
    if variable is None:
        return base, None
    current = load(variable.Note)
    _transition(base, current, consecutive=False)
    _require(current.revision == variable.Value, "Неверное значение RZVrevision комплекта.")
    return current, variable


def read_envelope(doc) -> Root | Child | None:
    top, _, store = _context(doc)
    return _current(doc, top, store)[0]


def write_envelope(doc, value: Root | Child) -> None:
    """Write only the outer envelope, including for the very first save."""
    _require(not doc.ReadOnly, "Документ доступен только для чтения.")
    _check_kind(doc, value)
    raw = dump(value)
    top, group, store = _context(doc)
    old, variable = _current(doc, top, store)
    if store is None:
        _initial(value)
    else:
        _require(old is not None, "Нельзя заменить запись одиночной детали.")
        _transition(old, value, consecutive=True)
    if isinstance(value, Child):
        storage.resolve_roles(doc, value.record)
    if store is None:
        storage._add_base(doc.UserDataStoragesMng, group, top, raw)
    else:
        storage._advance(top, variable, value.revision, raw)
    _require(read_envelope(doc) == value, "Не подтверждена запись комплекта.")


def _source(h, expected):
    """The stored envelope stays unchanged until the kit commits its new revision."""
    h.assert_current()
    doc = h.document
    _require(doc.DocumentType == PART and not doc.ReadOnly and h.role != 'root',
             "Ожидалось доступное для изменения звено.")
    if expected is None:
        top, _, store = _context(doc)
        _require(not doc.PathName and store is None and storage._revision_variable(top) is None,
                 "Не подтверждена новая деталь без записи.")
    else:
        _require(isinstance(expected, Child) and expected.role == h.role
                 and read_envelope(doc) == expected, "Запись связанного звена изменилась.")
    h.assert_current()


def _measure_member(h, stored, record, element):
    # The in-memory candidate is measured before writing its containing Child.
    _source(h, stored)
    snapshot = tree.inspect_verified(h.document, record)
    _source(h, stored)
    result = update._measure(h, record, element, snapshot)
    _source(h, stored)
    return replace(result, envelope=stored)


def capture_member(h: Handle, child: Child) -> update.Snapshot:
    _require(isinstance(child, Child), "Ожидалась запись звена.")
    record = child.record
    element = application_catalog().get(record.element)
    return _measure_member(h, child, record, element)


def _blank(h):
    _source(h, None)
    _require(h.expected_path is None, "Деталь уже была сохранена.")
    api = update.WindowsCom()
    top = api.query(h.document, "IKompasDocument3D").TopPart
    objects = api.query(top, "IModelContainer").Objects(0)
    for obj in tree._items(objects):
        model = api.query(obj, "IModelObject")
        if model.ModelObjectType in (7, 8):
            # v24 also enumerates edges and vertices of the default axes.
            model = api.query(model.Owner, "IModelObject")
        kind = model.ModelObjectType
        _require(kind in tree.DEFAULTS and model.Reference
                 and api.query(top.DefaultObject(kind), "IModelObject").Reference == model.Reference,
                 "В заготовке уже есть операции.")
    h.assert_current()
    return h.document


def _new_member(h, member, catalog):
    element = catalog.get(member.key)
    params = prepare_inputs(element, dict(member.inputs), False)
    with ExitStack() as stack:
        context = update.BuildContext(h, False, stack=stack, take_part=lambda: _blank(h))
        record = workflow._build_new(context, element, params, str(uuid4()))
        result = _measure_member(h, None, record, element)
        workflow._check_created(context, result, record, element, params)
        return record


def build_member(h: Handle, member: Member, before: update.Snapshot | None) -> Record:
    """Build folded geometry only. The kit owns envelope writes, saves and file recovery."""
    h.assert_current()
    _require(h.role == member.role and h.role != 'root', "Неверная роль звена.")
    catalog = application_catalog()
    if before is None:
        return _new_member(h, member, catalog)

    child = before.envelope
    _require(isinstance(child, Child) and child.record == before.record
             and before.record.element == member.key and before.document is h.document,
             "Снимок относится к другой детали.")
    request = update.Change(dict(member.inputs), False)
    element, params, candidate = update._prepare_change(before, request, catalog)
    with update._exclusive(h) as (app, native):
        current = capture_member(h, child)
        if not update._same(before, current):
            raise update.UpdateError("STALE_SNAPSHOT", "Звено изменилось после измерения.")
        _require(not current.measurement.unfolded, "Сверните звено и сохраните его перед изменением.")
        if update._unchanged(current, candidate, request):
            return current.record

        def check_record(record):
            _require(record == child.record, "Неверная исходная запись звена.")
            _source(h, child)

        def restored():
            return update._same(current, capture_member(h, child))

        with update._undo_group(h, app, native, child, restored,
                                read_back=lambda: read_envelope(h.document)) as mark:
            view = tree.MemberRebuild(h, check_record)
            context = update.BuildContext(view, False, current, mark)
            candidate, _, refs = update._build_change(context, element, params, candidate, keep_ids=True)
            result = _measure_member(h, child, candidate, element)
            update._check_result(current, result, candidate, request, params, refs)
            tree.highlight_issues(h.document, result.tree)
        return candidate
