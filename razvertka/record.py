"""Versioned, document-local description of an element. No COM dependencies."""
from dataclasses import asdict, dataclass
import json
from uuid import UUID

from razvertka.catalog import application_catalog


ROLES = ("profile", "shell", "unbend", "trimSketch", "cut", "rebend")


class RecordError(ValueError):
    pass


def _require(valid, message):
    if not valid:
        raise RecordError(message)


def _keys(value, expected):
    _require(type(value) is dict and value.keys() == set(expected),
             "Неполный или неизвестный состав полей записи.")


@dataclass(frozen=True)
class Record:
    instance: str
    input: dict
    seam: dict
    sheet: dict
    features: dict
    schema: int = 1
    element: str = "cone.02"
    algorithm: int = 1
    revision: int = 1

    def parameters(self, catalog=None):
        """Compatibility accessor for the normalized geometry of this record."""
        registry = catalog if catalog is not None else application_catalog()
        try:
            element = registry.get(self.element)
            _require(registry.kind(self.element) == "part", "Ожидалась запись одиночной детали.")
            _require(self.algorithm == element.algorithm, "Версия алгоритма не поддерживается.")
            return element.unpack(self).geometry
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            raise RecordError("Неизвестный тип, версия или неверные параметры элемента.") from exc

    def validate(self, catalog=None):
        _require(type(self.schema) is int and self.schema == 1, "Неизвестная версия записи.")
        _require(all(type(v) is int and v > 0 for v in (self.revision, self.algorithm)),
                 "Неверная версия алгоритма или ревизия.")
        try:
            _require(type(self.instance) is str and str(UUID(self.instance)) == self.instance,
                     "Неверный UUID экземпляра.")
        except ValueError as exc:
            raise RecordError("Неверный UUID экземпляра.") from exc
        _require(type(self.element) is str and self.element and
                 all(type(v) is dict for v in (self.input, self.seam, self.sheet)),
                 "Неверный формат данных элемента.")
        _require(type(self.features) is dict and self.features and
                 all(type(k) is str and k.strip() for k in self.features) and
                 all(type(v) is str and v.strip() and "\0" not in v for v in self.features.values())
                 and len(set(self.features.values())) == len(self.features),
                 "Ссылка на операцию пуста или повторяется.")
        self.parameters(catalog)


def encode(record: Record, *, catalog=None) -> str:
    record.validate(catalog)
    return json.dumps(asdict(record), allow_nan=False, separators=(",", ":"))


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "Повторяющееся поле JSON.")
    return result


def decode(raw: str, *, catalog=None) -> Record:
    _require(type(raw) is str, "В хранилище ожидалась строка JSON.")
    try:
        data = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise RecordError("Повреждена запись плагина в детали.") from exc
    _keys(data, Record.__dataclass_fields__)
    record = Record(**data)
    record.validate(catalog)
    return record
