"""API7 document storage. Only write_record may create the named storage."""
from typing import Dict, Optional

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
    from ruled_lap_v24 import WindowsCom

    if doc.DocumentType != 4:
        raise StorageError("Ожидался документ детали.")
    query = WindowsCom().query
    part = query(doc, "IKompasDocument3D").TopPart
    return part, query(doc, "IKompasDocument1")


def _read(store, catalog=None):
    comment, raw, index = store.GetObject(KEY)
    if comment != KEY or index < 0:
        raise StorageError("В хранилище отсутствует запись элемента.")
    return decode(raw, catalog=catalog)


def _revision_variable(part):
    from ruled_lap_v24 import WindowsCom

    return WindowsCom().query(part, "IFeature7").Variable(False, False, REVISION)


def _current(part, store, catalog=None):
    base = _read(store, catalog)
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
    return None if store is None else _current(part, store, catalog)[0]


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


def write_record(doc, record: Record, *, catalog=None) -> None:
    if doc.ReadOnly:
        raise StorageError("Деталь открыта только для чтения.")
    raw = encode(record, catalog=catalog)
    resolve_roles(doc, record, catalog=catalog)
    part, _ = _context(doc)
    manager = doc.UserDataStoragesMng
    group = manager.Item(part)
    store = group.Item(NAME) if group is not None else None
    if store is None:
        if record.revision != 1:
            raise StorageError("Первичная запись должна иметь ревизию 1.")
        if group is None:
            group = manager.Add(part)
            if group is None:
                raise StorageError("Не удалось создать коллекцию хранилищ детали.")
        store = group.Add(NAME)
        if store is None or store.AddObject("", raw, KEY) < 0:
            raise StorageError("Не удалось записать параметры в деталь.")
    else:
        old, variable = _current(part, store, catalog)
        if (old.instance != record.instance or old.element != record.element
                or old.algorithm != record.algorithm or record.revision != old.revision + 1):
            raise StorageError("Изменился экземпляр или ревизия детали.")
        # Repeated undo/redo of SetObject loses the named storage on v24.
        # Leave the original record intact. Undo of AddVariable restores it.
        if variable is None:
            if not part.IsVariableNameValid(REVISION) or part.AddVariable(REVISION, record.revision, raw) is None:
                raise StorageError("Не удалось создать переменную ревизии детали.")
        else:
            variable.Note = raw
            variable.Value = record.revision
    if read_record(doc, catalog=catalog) != record:
        raise StorageError("Контрольное чтение параметров не совпало с записью.")
