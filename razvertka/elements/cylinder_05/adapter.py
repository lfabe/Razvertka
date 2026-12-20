"""Catalog entry for the inclined cylinder."""
from razvertka.catalog import Prepared
from razvertka.elements.cylinder_01.adapter import Cylinder, _number
from razvertka.elements.cylinder_01.reader import TOL
from razvertka.kompas_v24.tree import INCLINED_TYPES
from .geometry import Inclined
from .reader import measure, tolerance


class InclinedCylinder(Cylinder):
    key = "cylinder.05"
    title = "Цилиндрический тип 5"
    dimensions = (*Cylinder.dimensions, "A", "C1", "C2", "B")
    role_types = INCLINED_TYPES

    def form(self, measurement=None):
        from .form import InclinedForm
        return InclinedForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}:
            raise ValueError("Укажите размеры цилиндра, наклон оси, оба среза и шов.")
        basis = inputs["basis"]
        if basis not in ("inner", "outer"):
            raise ValueError("Укажите базу диаметра.")
        values = {key: _number(inputs[key], key) for key in self.dimensions}
        d = values["D"] + (2*values["s"] if basis == "inner" else 0)
        lap = values.pop("L")
        geometry = Inclined(d, values["H"], values["s"], lap, values["A"],
                            values["C1"], values["C2"], values["B"])
        return Prepared(dict(basis=basis, **values), dict(mode="lap", width=lap),
                        dict(kFactor=.5), geometry)

    def measure(self, context, tree, record):
        return measure(tree, record)

    def same(self, left, right):
        return (left.basis == right.basis and
                all(abs(getattr(left, k)-getattr(right, k)) <= tolerance(k)
                    for k in (*self.dimensions, "shift", "stock")) and
                len(left.cut_extents) == len(right.cut_extents) and
                all(abs(x-y) <= TOL for x, y in zip(left.cut_extents, right.cut_extents)))

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)
