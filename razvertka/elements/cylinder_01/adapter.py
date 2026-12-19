"""Straight cylindrical pipe with an exact, constant overlap."""
import math

from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from .geometry import CylinderGeometry
from .reader import TOL, measure


DIMENSIONS = ("D", "H", "s", "L")


def _number(value, key):
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"Введите число в поле «{key}».") from None
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"Введите конечное число в поле «{key}».")
    if key not in ("A", "B") and value <= 0:
        raise ValueError(f"В поле «{key}» нужно положительное число.")
    return value


class Cylinder:
    key = "cylinder.01"
    title = "Цилиндрический тип 1"
    group = "Патрубки"
    algorithm = 1
    dimensions = DIMENSIONS
    role_types = tree.SHELL_TYPES

    def form(self, measurement=None):
        from .form import CylinderForm
        return CylinderForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", *DIMENSIONS}:
            raise ValueError("Задайте диаметр, высоту, толщину и нахлёст цилиндра.")
        basis = inputs["basis"]
        if basis not in ("inner", "outer"):
            raise ValueError("Укажите базу диаметра.")
        d, h, s, lap = (_number(inputs[key], key) for key in DIMENSIONS)
        geometry = CylinderGeometry(d + 2*s if basis == "inner" else d, h, s, lap)
        return Prepared(dict(basis=basis, D=d, H=h, s=s), dict(mode="lap", width=lap),
                        dict(kFactor=.5), geometry)

    def unpack(self, record):
        if (record.features.keys() != self.role_types.keys() or
                record.input.keys() != {"basis", *self.dimensions} - {"L"} or
                record.seam.keys() != {"mode", "width"} or record.seam["mode"] != "lap" or
                record.sheet != {"kFactor": .5}):
            raise ValueError("Неверная запись цилиндра.")
        values = dict(record.input, L=record.seam["width"])
        if any(type(values[k]) not in (float, int) for k in self.dimensions):
            raise ValueError("В записи цилиндра ожидались числа.")
        return self.prepare(values)

    def inspect_tree(self, doc, record):
        return tree.inspect_tree(doc, record)

    def measure(self, context, tree, record):
        return measure(tree, record)

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)

    def verify(self, context, roles, params):
        if roles.keys() != self.role_types.keys():
            raise ValueError("Не подтверждены операции цилиндра.")
        if context.before and context.before.roles != tuple(sorted((k, v.Reference) for k, v in roles.items())):
            raise ValueError("Изменились ссылки на операции цилиндра.")

    def same(self, left, right):
        return left.basis == right.basis and all(
            abs(getattr(left, k) - getattr(right, k)) <= TOL for k in self.dimensions)

    def matches(self, actual, params):
        expected = dict(params.input, L=params.seam["width"])
        return actual.basis == expected["basis"] and all(
            abs(getattr(actual, k) - expected[k]) <= TOL for k in self.dimensions)
