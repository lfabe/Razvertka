"""Conical branch with two cutting planes."""
from ..cone_03.adapter import SectionAdapter
from .geometry import RidgeCone


class Cone4(SectionAdapter):
    key = "cone.04"
    title = "Конический тип 4 · два среза"
    dimensions = ("D", "H", "A", "C1", "C2", "B", "s", "L")

    def form(self, measurement=None):
        from .form import Cone4Form
        return Cone4Form(self, measurement)

    @staticmethod
    def geometry(v, diameter, lap):
        return RidgeCone(diameter, v["H"], v["A"], v["C1"], v["C2"], v["B"], v["s"], lap)

    def measure(self, context, snapshot, record):
        from .reader import measure
        return measure(context.session.document, snapshot, record)
