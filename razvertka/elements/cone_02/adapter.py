"""Cone element backed by the sheet-metal macro and API7."""
from dataclasses import dataclass, replace
import math
from types import SimpleNamespace

from geometry import Parameters, shell_profile
from . import edit as cone_edit
from .roles import cone_roles
from .reader import TOL
from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from ruled_lap_v24 import WindowsCom, build


@dataclass(frozen=True)
class EditRequest:
    """V06 input, retained for the earlier probes."""
    basis: str
    D: float
    d: float
    H: float
    s: float
    L: float
    flat: bool

    @property
    def inputs(self):
        return dict(basis=self.basis, D=self.D, d=self.d, H=self.H, s=self.s, L=self.L)

    def next_record(self, old):
        params = Cone().prepare(self.inputs)
        return replace(old, revision=old.revision + 1, input=params.input, seam=params.seam)


def _number(value):
    if isinstance(value, str):
        value = float(value.strip().replace(",", "."))
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Неверный числовой параметр конуса.")
    return value


class Cone:
    key = "cone.02"
    title = "Конический тип 2"
    group = "Патрубки"
    algorithm = 1

    def form(self, measurement=None):
        from .form import ConeForm
        return ConeForm(self, measurement)

    def prepare(self, inputs):
        if type(inputs) is not dict or set(inputs) != {"basis", "D", "d", "H", "s", "L"}:
            raise ValueError("Ожидаются база диаметров и пять размеров конуса.")
        basis = inputs["basis"]
        if basis not in ("outer", "inner"):
            raise ValueError("Неизвестная база диаметров.")
        D, d, H, s, width = (_number(inputs[k]) for k in ("D", "d", "H", "s", "L"))
        p = Parameters.for_cone(D, d, H, s, width, inner=basis == "inner")
        return Prepared(dict(basis=basis, D=D, d=d, H=H, s=s),
                        dict(mode="lap", width=width), dict(kFactor=.5), p)

    def unpack(self, record):
        if (record.features.keys() != tree.TYPES.keys() or
                record.input.keys() != {"basis", "D", "d", "H", "s"} or
                record.seam.keys() != {"mode", "width"} or record.seam["mode"] != "lap"
                or record.sheet != {"kFactor": .5}):
            raise ValueError("Не подтверждена схема конуса.")
        values = dict(record.input, L=record.seam["width"])
        if any(type(values[k]) not in (int, float) for k in ("D", "d", "H", "s", "L")):
            raise ValueError("В записи конуса ожидались числа.")
        return self.prepare(values)

    def inspect_tree(self, doc, record):
        return tree.inspect_tree(doc, record)

    def measure(self, context, tree, record):
        return cone_edit.measure_cone(context.session.document, tree, record)

    def build(self, context, params, roles):
        if roles:
            cone_edit.change(context.session, context.before, params.geometry, context.flat, context.mark)
            return roles

        def add(kind, visible):
            if kind != 4 or not visible:
                raise RuntimeError("Ожидалось создание видимой детали.")
            return context.create_part()

        factory = SimpleNamespace(Documents=SimpleNamespace(Add=add))
        p = params.geometry
        arcs = [SimpleNamespace(cx=a["center"][0], cy=a["center"][1],
                                radius=a["radius"], a=math.radians(a["start_deg"]),
                                b=math.radians(a["start_deg"] + a["sweep_deg"]))
                for a in shell_profile(p)]
        build(factory, WindowsCom(), arcs, None, "contact", p=p,
              check_unfold=True, leave_flat=context.flat)
        context.session.assert_current()
        return cone_roles(context.session.document)

    def verify(self, context, roles, params):
        # build() and change() already verify the solid, seam and two unfolding cycles.
        if roles.keys() != tree.TYPES.keys():
            raise ValueError("Не подтверждены шесть операций конуса.")
        if context.before and context.before.roles != tuple(sorted((k, v.Reference) for k, v in roles.items())):
            raise ValueError("Изменились ссылки на операции конуса.")

    def same(self, left, right):
        return (left.basis == right.basis and
                all(abs(getattr(left, k) - getattr(right, k)) <= TOL for k in ("D", "d", "H", "s", "L")))

    def matches(self, actual, params):
        values = dict(params.input, L=params.seam["width"])
        return (actual.basis == values["basis"] and
                all(abs(getattr(actual, k) - values[k]) <= TOL for k in ("D", "d", "H", "s", "L")))
