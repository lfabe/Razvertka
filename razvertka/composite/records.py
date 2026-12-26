"""Schema 2 for document ownership. A linked part never exposes a top-level v1 Record."""
from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import math
from pathlib import PureWindowsPath
from types import MappingProxyType
from typing import Mapping
from uuid import UUID

from razvertka.record import Record, decode, encode
from .model import KitError, Pose


def element_for(key, algorithm):
    """Resolve the persisted contract even during recovery, before normal routing."""
    from razvertka.elements.elbow_01.adapter import Elbow
    from razvertka.elements.elbow_02.adapter import RectElbow
    from razvertka.elements.elbow_03.adapter import PolygonElbow
    from razvertka.elements.elbow_04.adapter import Diffuser
    from razvertka.elements.transition_02.adapter import Duck
    from razvertka.elements.tee_01.adapter import Tee1
    from razvertka.elements.tee_02.adapter import Tee2
    from razvertka.elements.tee_03.adapter import Tee3
    from razvertka.elements.tee_04.adapter import Tee4
    from razvertka.elements.tee_05.adapter import Tee5

    for kind in (Duck, Elbow, RectElbow, PolygonElbow, Tee1, Tee2, Tee3, Tee4, Tee5, Diffuser):
        if type(algorithm) is int and key == kind.key and algorithm == kind.algorithm:
            return kind()
    raise KitError('INVALID_RECORD', 'Неизвестный тип или алгоритм узла.')


@dataclass(frozen=True)
class Link:
    role: str
    instance: str
    key: str
    occurrence: str
    file: str
    revision: int  # Expected local Record.revision, independent of the kit revision.
    pose: Pose


@dataclass(frozen=True)
class Root:
    schema: int
    algorithm: int
    key: str
    instance: str
    revision: int
    inputs: Mapping
    links: tuple[Link, ...]

    def __post_init__(self):
        _require(isinstance(self.inputs, Mapping) and isinstance(self.links, (tuple, list)),
                 "Неверные параметры или список звеньев сборки.")
        object.__setattr__(self, 'inputs', MappingProxyType(dict(self.inputs)))
        object.__setattr__(self, 'links', tuple(self.links))


class _RecordSnapshot:
    """Record v1 requires real dicts. Give callers a copy without sharing mutable fields."""

    def __set__(self, child, record):
        object.__setattr__(child, '_record', deepcopy(record))

    def __get__(self, child, owner):
        if child is None:
            # No default for this required dataclass field.
            raise AttributeError('record')
        return deepcopy(child._record)


@dataclass(frozen=True)
class Child:
    schema: int
    parent: str
    root_file: str
    role: str
    revision: int  # Common Root.revision, even when the geometry did not change.
    record: Record = _RecordSnapshot()


def _require(ok, message, role=None):
    if not ok:
        raise KitError("INVALID_RECORD", message, role)


def _text(value):
    return type(value) is str and value.strip() and '\0' not in value


def _uuid(value):
    try:
        return type(value) is str and str(UUID(value)) == value
    except ValueError:
        return False


def _positive(value):
    return type(value) is int and value > 0


def _filename(name, suffix):
    _require(_text(name) and name.casefold().endswith(suffix)
             and name[:-len(suffix)].strip(' .')
             and not any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)
             and not PureWindowsPath(name).is_reserved(),
             f"Ожидалось имя файла {suffix} без пути.")


def _number(v):
    return type(v) in (float, int) and math.isfinite(v)


def _pose(pose, role):
    _require(type(pose) is Pose, "Нет размещения звена.", role)
    for v in (pose.origin, pose.x, pose.y, pose.z):
        _require(type(v) is tuple and len(v) == 3 and all(map(_number, v)),
                 "Неверные координаты звена.", role)
    x, y, z = pose.x, pose.y, pose.z
    cross = (x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0])
    _require(all(abs(math.hypot(*v)-1) <= 1e-9 for v in (x, y, z))
             and abs(math.sumprod(x, y)) <= 1e-9 and math.dist(cross, z) <= 1e-9,
             "Оси звена не образуют правую ортонормированную систему.", role)


def _root(root):
    element = element_for(root.key, root.algorithm)
    _require(_uuid(root.instance), "Неверный UUID сборки.")
    inputs = dict(root.inputs)
    _require(all(type(k) is str and (type(v) is str if k == 'basis' else _number(v))
                 for k, v in inputs.items()), "Неверный формат параметров сборки.")
    layout = element.prepare(inputs)
    expected = {member.role: member.key for member in layout.members}
    instances, files, occurrences = {root.instance}, set(), set()
    for link in root.links:
        _require(type(link) is Link and _text(link.role), "Неверная ссылка на звено.")
        role = link.role
        _require(role in expected and expected.pop(role) == link.key,
                 "Неизвестная или повторная роль либо неверный тип звена.", role)
        _require(_uuid(link.instance) and link.instance not in instances,
                 "UUID звена неверен или повторяется.", role)
        _require(_text(link.occurrence) and link.occurrence not in occurrences,
                 "ID вхождения пуст или повторяется.", role)
        _filename(link.file, '.m3d')
        _require(link.file.casefold() not in files, "Повтор имени файла детали.", role)
        _require(_positive(link.revision), "Неверная ревизия звена.", role)
        _pose(link.pose, role)
        instances.add(link.instance)
        occurrences.add(link.occurrence)
        files.add(link.file.casefold())
    _require(not expected, "Пропущены звенья сборки: " + ', '.join(expected))


def _validate(value):
    _require(type(value) in (Root, Child), "Ожидалась запись комплекта.")
    _require(type(value.schema) is int and value.schema == 2, "Неизвестная версия комплекта.")
    _require(_positive(value.revision), "Неверная общая ревизия.")
    if isinstance(value, Root):
        _root(value)
    else:
        _require(_text(value.role) and value.role != 'root', "Не указана роль звена.")
        _filename(value.root_file, '.a3d')
        record = value.record
        _require(type(record) is Record and _uuid(value.parent)
                 and value.parent != record.instance, "Неверная принадлежность звена.", value.role)
        record.validate()


def _unique(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs), "Повтор поля JSON в записи комплекта.")
    return data


def _json(value):
    return json.dumps(value, allow_nan=False, separators=(',', ':'))


def dump(value: Root | Child) -> str:
    try:
        _validate(value)
        if isinstance(value, Child):
            return _json(dict(schema=value.schema, parent=value.parent, root_file=value.root_file,
                              role=value.role, revision=value.revision,
                              record=json.loads(encode(value.record))))
        return _json(dict(schema=value.schema, algorithm=value.algorithm, key=value.key,
                          instance=value.instance, revision=value.revision, inputs=dict(value.inputs),
                          links=[asdict(link) for link in value.links]))
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        raise KitError("INVALID_RECORD", "Не удалось записать параметры комплекта.") from exc


def _link(data):
    _require(type(data) is dict and type(data.get('pose')) is dict, "Нет размещения звена.")
    vectors = data['pose']
    _require(all(type(v) is list for v in vectors.values()), "Неверные векторы размещения.")
    data['pose'] = Pose(**{k: tuple(v) for k, v in vectors.items()})
    return Link(**data)


def load(raw: str) -> Root | Child:
    _require(type(raw) is str, "В хранилище ожидалась строка JSON.")
    try:
        data = json.loads(raw, object_pairs_hook=_unique)
        _require(type(data) is dict, "Ожидалась запись комплекта.")
        if 'record' in data:
            data['record'] = decode(_json(data['record']))
            value = Child(**data)
        else:
            _require(type(data.get('links')) is list, "Нет списка звеньев сборки.")
            data['links'] = tuple(_link(link) for link in data['links'])
            value = Root(**data)
        _validate(value)
        return value
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        raise KitError("INVALID_RECORD", "Повреждена запись комплекта.") from exc


def match(root: Root, children: dict[str, Child]) -> None:
    """Check ownership, not live document paths, occurrences or measured geometry."""
    _require(type(root) is Root and type(children) is dict, "Ожидались сборка и её звенья.")
    try:
        _validate(root)
        _require(children.keys() == {link.role for link in root.links}, "Неполный или чужой комплект.")
        root_file = None
        for link in root.links:
            child = children[link.role]
            _require(type(child) is Child, "Ожидалась запись звена.", link.role)
            _validate(child)
            record = child.record
            if root_file is None:
                root_file = child.root_file.casefold()
            if (child.role != link.role or child.parent != root.instance
                    or child.root_file.casefold() != root_file or child.revision != root.revision
                    or record.instance != link.instance or record.element != link.key
                    or record.revision != link.revision):
                raise KitError("LINK_MISMATCH", "Не совпадает принадлежность или ревизия звена.",
                               link.role)
    except (ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        raise KitError("INVALID_RECORD", "Некорректная запись комплекта.") from exc
