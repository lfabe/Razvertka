"""Catalog adapter for the left and right sections of type 4."""
from razvertka.catalog import Prepared
from razvertka.elements.cylinder_01.adapter import Cylinder, _number
from razvertka.elements.cylinder_01.reader import TOL
from razvertka.kompas_v24.tree import RIDGE_TYPES
from .geometry import Ridge


class RidgeCylinder(Cylinder):
    key = "cylinder.04"
    title = "Цилиндрический тип 4"
    dimensions = (*Cylinder.dimensions, "C1", "C2", "B")
    role_types = RIDGE_TYPES

    def form(self, measurement=None):
        from .form import RidgeForm
        return RidgeForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}:
            raise ValueError("Укажите размеры, углы левой и правой плоскостей и положение шва.")
        basis = inputs["basis"]
        if basis not in ("inner", "outer"):
            raise ValueError("Укажите базу диаметра.")
        values = {key: _number(inputs[key], key) for key in self.dimensions}
        diameter = values["D"] + (2*values["s"] if basis == "inner" else 0)
        lap = values.pop("L")
        geometry = Ridge(diameter, values["H"], values["s"], lap,
                         values["C1"], values["C2"], values["B"])
        return Prepared(dict(basis=basis, **values), dict(mode="lap", width=lap),
                        dict(kFactor=.5), geometry)

    def measure(self, context, tree, record):
        from .reader import measure
        return measure(tree, record)

    def same(self, left, right):
        return super().same(left, right) and abs(left.margin-right.margin) <= TOL

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)
