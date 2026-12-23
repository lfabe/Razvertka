"""Two parallel circular sections with an offset along X."""
from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from ..cone_03.adapter import SectionAdapter
from ..cylinder_01.adapter import _number
from .geometry import EccentricCone
from .trim import cut_path, native_profiles


class Cone5(SectionAdapter):
    key = "cone.05"
    title = "Конический тип 5 · смещение осей"
    dimensions = ("D", "d", "H", "X", "B", "s", "L")
    role_types = tree.ECCENTRIC_TYPES

    def form(self, measurement=None):
        from .form import Cone5Form
        return Cone5Form(self, measurement)

    def prepare(self, inputs):
        if (type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}
                or inputs["basis"] not in ("inner", "outer")):
            raise ValueError("Укажите базу диаметров и семь параметров патрубка.")
        basis = inputs["basis"]
        v = {k: _number(inputs[k], k) for k in self.dimensions}
        constructor = EccentricCone.from_inner if basis == "inner" else EccentricCone
        p = constructor(*v.values())
        native_profiles(p)
        cut_path(p)
        width = v.pop("L")
        return Prepared(dict(v, basis=basis), dict(mode="lap", width=width), dict(kFactor=.5), p)

    def measure(self, context, snapshot, record):
        from .reader import measure
        return measure(context.session.document, snapshot, record)

    def build(self, context, params, roles):
        from .model import build
        return build(context, params.geometry, roles)
