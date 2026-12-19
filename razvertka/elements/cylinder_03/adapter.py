"""Catalog entry for the two-cut cylinder."""
from razvertka.catalog import Prepared
from razvertka.elements.cylinder_01.adapter import Cylinder, _number
from razvertka.elements.cylinder_01.reader import TOL
from razvertka.kompas_v24.tree import DOUBLE_TYPES
from .geometry import DoubleCut


class DoubleCylinder(Cylinder):
    key = "cylinder.03"
    title = "Цилиндрический тип 3"
    dimensions = (*Cylinder.dimensions, "A1", "A2", "A3", "B")
    role_types = DOUBLE_TYPES

    def form(self, measurement=None):
        from .form import DoubleForm
        return DoubleForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}:
            raise ValueError("Укажите размеры цилиндра, углы обоих срезов, поворот и шов.")
        basis = inputs["basis"]
        if basis not in ("inner", "outer"):
            raise ValueError("Укажите базу диаметра.")
        values = {key: _number(inputs[key], key) for key in self.dimensions}
        d = values["D"] + (2*values["s"] if basis == "inner" else 0)
        lap = values.pop("L")
        geometry = DoubleCut(d, values["H"], values["s"], lap, values["A1"],
                             values["A2"], values["A3"], values["B"])
        return Prepared(dict(basis=basis, **values), dict(mode="lap", width=lap),
                        dict(kFactor=.5), geometry)

    def measure(self, context, tree, record):
        from .reader import measure
        return measure(tree, record)

    def same(self, left, right):
        return super().same(left, right) and abs(left.shift-right.shift) <= TOL

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)
