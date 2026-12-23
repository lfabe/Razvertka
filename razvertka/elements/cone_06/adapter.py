"""Conical pipe cut at both ends, ID 216."""
import math

from razvertka.catalog import Prepared
from razvertka.kompas_v24.tree import TILTED_CONE_TYPES
from ..cone_03.adapter import SectionAdapter
from ..cylinder_01.adapter import _number
from .geometry import TiltedCone


class Cone6(SectionAdapter):
    key = "cone.06"
    role_types = TILTED_CONE_TYPES
    title = "Конический тип 6 · наклонные торцы"
    dimensions = ("D", "d", "H", "E", "F", "B", "s", "L")

    def form(self, measurement=None):
        from .form import Cone6Form
        return Cone6Form(self, measurement)

    def prepare(self, inputs):
        if (type(inputs) is not dict or set(inputs) != {"basis", *self.dimensions}
                or inputs["basis"] not in ("inner", "outer")):
            raise ValueError("Укажите базу диаметров и восемь параметров патрубка.")
        v = {k: _number(inputs[k], k) for k in self.dimensions}
        basis = inputs["basis"]
        if not v["D"] > v["d"] > 0:
            raise ValueError("Требуется D > d > 0.")
        k = (v["D"]-v["d"])*math.cos(math.radians(v["E"]))/(2*v["H"])
        delta = 2*v["s"]*math.hypot(1., k) if basis == "inner" else 0.
        width = v.pop("L")
        p = TiltedCone(v["D"]+delta, v["d"]+delta, v["H"], v["E"], v["F"], v["B"], v["s"], width)
        return Prepared(dict(v, basis=basis), dict(mode="lap", width=width), dict(kFactor=.5), p)

    def build(self, context, params, roles):
        from ..cone_03.model import build
        from .reader import check_contact, check_flat
        return build(context, params.geometry, roles, two_rims=True,
                     verify_contact=check_contact, verify_flat=check_flat)

    def measure(self, context, snapshot, record):
        from .reader import measure
        return measure(context.session.document, snapshot, record)
