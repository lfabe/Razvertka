"""Shared API7 storage primitives and the standalone part reader/writer."""
from typing import Dict, Optional

from razvertka.catalog import application_catalog
from razvertka.record import Record, decode, encode


NAME = "Razvertka"
KEY = "record"
REVISION = "RZVrevision"


class StorageError(RuntimeError):
    pass


class MissingLink(StorageError):
    def __init__(self, role):
        self.role = role
        super().__init__(f"Утрачена связь с операцией {role}.")


def _context(doc):
    if doc.DocumentType != 4:
        raise StorageError("Ожидался документ детали.")
    return _model_context(doc)


def _model_context(doc):
    from ruled_lap_v24 import WindowsCom

    query = WindowsCom().query
    part = query(doc, "IKompasDocument3D").TopPart
    return part, query(doc, "IKompasDocument1")


def _raw(store):
    comment, raw, index = store.GetObject(KEY)
    if comment != KEY or index < 0:
        raise StorageError("В хранилище отсутствует запись элемента.")
    return raw


def _revision_variable(part):
    from ruled_lap_v24 import WindowsCom

    return WindowsCom().query(part, "IFeature7").Variable(False, False, REVISION)


def _standalone(record, catalog):
    element = (catalog or application_catalog()).get(record.element)
    if getattr(element, "member_only", False):
        raise StorageError("Отсутствует запись о принадлежности звена комплекту.")


def _current(part, raw, catalog=None):
    base = decode(raw, catalog=catalog)
    _standalone(base, catalog)
    variable = _revision_variable(part)
    if variable is None:
        return base, None
    current = decode(variable.Note, catalog=catalog)
    if (current.instance != base.instance or current.element != base.element
            or current.algorithm != base.algorithm or current.revision <= base.revision
            or current.revision != variable.Value):
        raise StorageError("Переменная RZVrevision не соответствует исходной записи детали.")
    return current, variable


def read_record(doc, *, catalog=None) -> Optional[Record]:
    part, _ = _context(doc)
    group = doc.UserDataStoragesMng.Item(part)
    if group is None:
        return None
    store = group.Item(NAME)
    return None if store is None else _current(part, _raw(store), catalog)[0]


def feature_ids(doc, objects):
    part, ids = _context(doc)
    return {role: ids.GetObjectId(obj, part) for role, obj in objects.items()}


def resolve_roles(doc, record: Record, *, catalog=None) -> Dict[str, object]:
    record.validate(catalog)
    part, ids = _context(doc)
    result = {}
    for role, key in record.features.items():
        try:
            obj = ids.FindObjectById(key, part)
        except Exception as exc:
            # v24 can raise an OLE error instead of returning None for a broken ID.
            raise MissingLink(role) from exc
        if obj is None or ids.GetObjectId(obj, part) != key:
            raise MissingLink(role)
        result[role] = obj
    return result


def _add_base(manager, group, part, raw):
    if group is None:
        group = manager.Add(part)
        if group is None:
            raise StorageError("Не удалось создать коллекцию хранилищ документа.")
    store = group.Add(NAME)
    if store is None or store.AddObject("", raw, KEY) < 0:
        raise StorageError("Не удалось записать параметры в документ.")


def _advance(part, variable, revision, raw):
    # Repeated undo/redo of SetObject loses the named storage on v24.
    # Leave the original record intact. Undo of AddVariable restores it.
    if variable is None:
        if not part.IsVariableNameValid(REVISION) or part.AddVariable(REVISION, revision, raw) is None:
            raise StorageError("Не удалось создать переменную ревизии документа.")
    else:
        variable.Note = raw
        variable.Value = revision


def write_record(doc, record: Record, *, catalog=None) -> None:
    if doc.ReadOnly:
        raise StorageError("Деталь открыта только для чтения.")
    raw = encode(record, catalog=catalog)
    _standalone(record, catalog)
    resolve_roles(doc, record, catalog=catalog)
    part, _ = _context(doc)
    manager = doc.UserDataStoragesMng
    group = manager.Item(part)
    store = group.Item(NAME) if group is not None else None
    if store is None:
        if record.revision != 1:
            raise StorageError("Первичная запись должна иметь ревизию 1.")
        _add_base(manager, group, part, raw)
    else:
        old, variable = _current(part, _raw(store), catalog)
        if (old.instance != record.instance or old.element != record.element
                or old.algorithm != record.algorithm or record.revision != old.revision + 1):
            raise StorageError("Изменился экземпляр или ревизия детали.")
        _advance(part, variable, record.revision, raw)
    if read_record(doc, catalog=catalog) != record:
        raise StorageError("Контрольное чтение параметров не совпало с записью.")
