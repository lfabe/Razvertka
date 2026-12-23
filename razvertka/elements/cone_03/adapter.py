"""Shared section adapter and the single-slope cone (ID 213)."""
import math

from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from ..cylinder_01.adapter import _number
from .geometry import ObliqueCone


class SectionAdapter:
    algorithm = 1
    group = "Патрубки"
    role_types = tree.CONE_SECTION_TYPES

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}:
            raise ValueError("Укажите все размеры и углы конического патрубка.")
        basis = inputs["basis"]
        if basis not in ("inner", "outer"):
            raise ValueError("Выберите базу диаметра.")
        v = {k: _number(inputs[k], k) for k in self.dimensions}
        if not 0 < v["A"] < 180:
            raise ValueError("Угол конуса должен быть больше 0° и меньше 180°.")
        offset = 2*v["s"]/math.cos(math.radians(v["A"]/2)) if basis == "inner" else 0.
        lap = v.pop("L")
        p = self.geometry(v, v["D"]+offset, lap)
        return Prepared(dict(v, basis=basis), dict(mode="lap", width=lap), dict(kFactor=.5), p)

    def unpack(self, record):
        if (record.features.keys() != self.role_types.keys() or
                record.input.keys() != {"basis", *self.dimensions} - {"L"} or
                record.seam.keys() != {"mode", "width"} or record.seam["mode"] != "lap"
                or record.sheet != {"kFactor": .5}):
            raise ValueError("Не подтверждена запись конического патрубка.")
        values = dict(record.input, L=record.seam["width"])
        if any(type(values[k]) not in (float, int) for k in self.dimensions):
            raise ValueError("В записи конуса ожидались числа.")
        return self.prepare(values)

    def inspect_tree(self, doc, record):
        return tree.inspect_tree(doc, record)

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)

    def verify(self, context, roles, params):
        if roles.keys() != self.role_types.keys():
            raise ValueError("Не подтверждён состав операций конуса.")
        if context.before and context.before.roles != tuple(sorted((k, v.Reference) for k, v in roles.items())):
            raise ValueError("Изменились ссылки на операции конуса.")

    def same(self, left, right):
        return (left.basis == right.basis and abs(left.stock-right.stock) <= .001
                and all(abs(getattr(left, k)-getattr(right, k)) <= tolerance(k) for k in self.dimensions)
                and left.fingerprint == right.fingerprint)

    def matches(self, actual, params):
        expected = dict(params.input, L=params.seam["width"])
        return actual.basis == expected["basis"] and all(
            abs(getattr(actual, k)-expected[k]) <= tolerance(k) for k in self.dimensions)


def tolerance(key):
    return 1e-8 if key in ("A", "B", "C1", "C2", "E", "F") else .001


class Cone3(SectionAdapter):
    key = "cone.03"
    title = "Конический тип 3 · косой срез"
    dimensions = ("D", "H1", "H2", "A", "B", "s", "L")

    def form(self, measurement=None):
        from .form import Cone3Form
        return Cone3Form(self, measurement)

    @staticmethod
    def geometry(v, diameter, lap):
        return ObliqueCone(diameter, v["H1"], v["H2"], v["A"], v["B"], v["s"], lap)

    def measure(self, context, snapshot, record):
        from .reader import measure
        return measure(context.session.document, snapshot, record)
