"""Versioned, document-local description of an element. No COM dependencies."""
from dataclasses import asdict, dataclass
import json
from math import isfinite
from uuid import UUID

from geometry import Parameters


ROLES = ("profile", "shell", "unbend", "trimSketch", "cut", "rebend")


class RecordError(ValueError):
    pass


def _require(valid, message):
    if not valid:
        raise RecordError(message)


def _keys(value, expected):
    _require(type(value) is dict and value.keys() == set(expected),
             "Неполный или неизвестный состав полей записи.")


def _number(value):
    return type(value) in (int, float) and isfinite(value)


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

    def parameters(self):
        """Normalize on demand. The stored input stays in the selected diameter basis."""
        _require(self.element == "cone.02" and self.algorithm == 1,
                 "Тип элемента или версия алгоритма не поддерживаются.")
        _keys(self.features, ROLES)
        _keys(self.input, ("basis", "D", "d", "H", "s"))
        _keys(self.seam, ("mode", "width"))
        _keys(self.sheet, ("kFactor",))
        _require(self.input["basis"] in ("outer", "inner"), "Неизвестная база диаметров.")
        _require(self.seam["mode"] == "lap" and self.sheet["kFactor"] == 0.5,
                 "Неизвестный тип шва или коэффициент нейтрального слоя.")
        dims = [self.input[k] for k in ("D", "d", "H", "s")] + [self.seam["width"]]
        try:
            _require(all(map(_number, dims)), "Неверный числовой параметр конуса.")
            return Parameters.for_cone(*dims, inner=self.input["basis"] == "inner")
        except (ValueError, ArithmeticError) as exc:
            raise RecordError("Недопустимые размеры конуса.") from exc

    def validate(self):
        _require(type(self.schema) is int and self.schema == 1, "Неизвестная версия записи.")
        _require(all(type(v) is int and v > 0 for v in (self.revision, self.algorithm)),
                 "Неверная версия алгоритма или ревизия.")
        try:
            _require(type(self.instance) is str and str(UUID(self.instance)) == self.instance,
                     "Неверный UUID экземпляра.")
        except ValueError as exc:
            raise RecordError("Неверный UUID экземпляра.") from exc
        _require(type(self.features) is dict and
                 all(type(v) is str and v.strip() and "\0" not in v for v in self.features.values())
                 and len(set(self.features.values())) == len(self.features),
                 "Ссылка на операцию пуста или повторяется.")
        self.parameters()


def encode(record: Record) -> str:
    record.validate()
    return json.dumps(asdict(record), allow_nan=False, separators=(",", ":"))


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "Повторяющееся поле JSON.")
    return result


def decode(raw: str) -> Record:
    _require(type(raw) is str, "В хранилище ожидалась строка JSON.")
    try:
        data = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise RecordError("Повреждена запись плагина в детали.") from exc
    _keys(data, Record.__dataclass_fields__)
    record = Record(**data)
    record.validate()
    return record
