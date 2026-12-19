"""One oblique plane, one sheet and four persistent operation links."""
from razvertka.catalog import Prepared
from razvertka.elements.cylinder_01.adapter import Cylinder, _number
from razvertka.kompas_v24.tree import OBLIQUE_TYPES
from .geometry import Oblique


class ObliqueCylinder(Cylinder):
    key = "cylinder.02"
    title = "Цилиндрический тип 2"
    dimensions = (*Cylinder.dimensions, "A", "B")
    role_types = OBLIQUE_TYPES

    def form(self, measurement=None):
        from .form import ObliqueForm
        return ObliqueForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}:
            raise ValueError("Ожидаются размеры цилиндра, угол среза и положение шва.")
        basis = inputs["basis"]
        if basis not in ("inner", "outer"):
            raise ValueError("Укажите базу диаметра.")
        d, h, s, lap, a, b = (_number(inputs[key], key) for key in self.dimensions)
        p = Oblique(d + 2*s if basis == "inner" else d, h, s, lap, a, b)
        return Prepared(dict(basis=basis, D=d, H=h, s=s, A=a, B=b),
                        dict(mode="lap", width=lap), dict(kFactor=.5), p)

    def measure(self, context, tree, record):
        from .reader import measure
        return measure(tree, record)

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)
