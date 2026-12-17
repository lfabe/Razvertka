"""API7 document storage. Only write_record may create the named storage."""
from typing import Dict, Optional

from razvertka.record import Record, decode, encode


NAME = "Razvertka"
KEY = "record"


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


def _read(store):
    comment, raw, index = store.GetObject(KEY)
    if comment != KEY or index < 0:
        raise StorageError("В хранилище отсутствует запись элемента.")
    return decode(raw)


def read_record(doc) -> Optional[Record]:
    part, _ = _context(doc)
    group = doc.UserDataStoragesMng.Item(part)
    if group is None:
        return None
    store = group.Item(NAME)
    return None if store is None else _read(store)


def feature_ids(doc, objects):
    part, ids = _context(doc)
    return {role: ids.GetObjectId(obj, part) for role, obj in objects.items()}


def resolve_roles(doc, record: Record) -> Dict[str, object]:
    record.validate()
    part, ids = _context(doc)
    result = {}
    for role, key in record.features.items():
        obj = ids.FindObjectById(key, part)
        if obj is None or ids.GetObjectId(obj, part) != key:
            raise MissingLink(role)
        result[role] = obj
    return result


def write_record(doc, record: Record) -> None:
    if doc.ReadOnly:
        raise StorageError("Деталь открыта только для чтения.")
    raw = encode(record)
    resolve_roles(doc, record)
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
        old = _read(store)
        if old.instance != record.instance or record.revision != old.revision + 1:
            raise StorageError("Изменился экземпляр или ревизия детали.")
        store.SetObject("", KEY, raw, KEY)
    if read_record(doc) != record:
        raise StorageError("Контрольное чтение параметров не совпало с записью.")
