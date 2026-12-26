"""Explicit registration of implemented sheet-metal elements."""
from dataclasses import dataclass
from typing import Protocol, Tuple


@dataclass(frozen=True)
class Prepared:
    """Original input for the record, plus normalized, element-specific geometry."""
    input: dict
    seam: dict
    sheet: dict
    geometry: object


class Element(Protocol):
    key: str
    title: str
    group: str
    algorithm: int

    def form(self, measurement=None): ...
    def prepare(self, inputs: dict) -> Prepared: ...
    def unpack(self, record) -> Prepared: ...
    def inspect_tree(self, doc, record): ...
    def measure(self, context, tree, record): ...
    def build(self, context, params: Prepared, roles: dict) -> dict: ...
    def verify(self, context, roles: dict, params: Prepared) -> None: ...
    def same(self, left, right) -> bool: ...
    def matches(self, actual, params: Prepared) -> bool: ...


def prepare_inputs(element: Element, inputs: dict, flat: bool) -> Prepared:
    """Keep handles, widgets and live API7 objects out of form data."""
    if type(flat) is not bool:
        raise ValueError("Не задано состояние развёртки.")
    if type(inputs) is not dict or not all(
            type(k) is str and type(v) in (str, int, float, bool) for k, v in inputs.items()):
        raise ValueError("Передайте значения полей формы.")
    if flat and not getattr(element, "native_flat", True):
        raise ValueError("Для острой вершины доступна отдельная развёртка в файле.")
    return element.prepare(dict(inputs))


class Composite(Protocol):
    key: str
    title: str
    group: str
    algorithm: int

    def form(self, measurement=None): ...
    def prepare(self, inputs: dict): ...
    def suffixes(self, inputs): ...
    def recover(self, measured, basis): ...
    def editable_fields(self, role, inputs): ...
    def requires_sync(self, origin, measurements): ...
    def plan_change(self, inputs, measurements): ...
    def moved(self, actual, expected, layout): ...


class Catalog:
    def __init__(self):
        self._elements = {}
        self._kinds = {}

    def register(self, element: Element) -> None:
        self._register(element, "part", ("unpack", "inspect_tree", "measure", "build", "verify", "same", "matches"))

    def register_composite(self, element: Composite) -> None:
        self._register(element, "composite", ("form", "suffixes", "recover", "editable_fields",
                                               "requires_sync", "plan_change", "moved"))

    def _register(self, element, kind, methods):
        for name in ("key", "title", "group"):
            value = getattr(element, name, None)
            if not isinstance(value, str) or not value or value.strip() != value:
                raise ValueError(f"Не заполнено поле {name} элемента каталога.")
        if type(getattr(element, "algorithm", None)) is not int or element.algorithm < 1:
            raise ValueError("Не указана версия алгоритма.")
        for method in ("prepare", *methods):
            if not callable(getattr(element, method, None)):
                raise ValueError(f"Для {element.key} не реализован метод {method}.")
        if element.key in self._elements:
            raise ValueError(f"Элемент {element.key} уже зарегистрирован.")
        self._elements[element.key] = element
        self._kinds[element.key] = kind

    def kind(self, key: str) -> str:
        return self._kinds[key]

    @property
    def has_composites(self):
        return "composite" in self._kinds.values()

    def get(self, key: str) -> Element | Composite:
        return self._elements[key]

    def list_ready(self) -> Tuple[Element | Composite, ...]:
        return tuple(e for e in self._elements.values() if not getattr(e,"member_only",False))

    def for_command(self,key):
        element = self.get(key)
        if getattr(element,"member_only",False):
            raise ValueError("Связанное звено доступно только в составе комплекта.")
        return element


def application_catalog() -> Catalog:
    from razvertka.elements.cone_01.adapter import SharpCone
    from razvertka.elements.cone_02.adapter import Cone
    from razvertka.elements.cone_03.adapter import Cone3
    from razvertka.elements.cone_04.adapter import Cone4
    from razvertka.elements.cone_05.adapter import Cone5
    from razvertka.elements.cone_06.adapter import Cone6
    from razvertka.elements.cylinder_01.adapter import Cylinder
    from razvertka.elements.cylinder_02.adapter import ObliqueCylinder
    from razvertka.elements.cylinder_03.adapter import DoubleCylinder
    from razvertka.elements.cylinder_04.adapter import RidgeCylinder
    from razvertka.elements.cylinder_05.adapter import InclinedCylinder
    from razvertka.elements.elbow_01.adapter import Elbow
    from razvertka.elements.elbow_02.adapter import RectElbow
    from razvertka.elements.elbow_03.adapter import PolygonElbow
    from razvertka.elements.elbow_04.adapter import Diffuser
    from razvertka.elements.shaped_rect.adapter import RectangularPipe
    from razvertka.elements.shaped_polygon.adapter import PolygonPipe
    from razvertka.elements.shaped_flatoval.adapter import FlatOvalPipe
    from razvertka.elements.tee_01.adapter import Tee1
    from razvertka.elements.tee_02.adapter import Tee2
    from razvertka.elements.tee_02.leg import CornerCylinder
    from razvertka.elements.tee_03.legs import Run, Tap
    from razvertka.elements.tee_03.adapter import Tee3
    from razvertka.elements.tee_04.adapter import Leg, Tee4
    from razvertka.elements.tee_05.adapter import Tee5
    from razvertka.elements.transition_01.adapter import Transition1
    from razvertka.elements.transition_02.adapter import Duck
    from razvertka.elements.transition_round_rect.adapter import Transition2

    catalog = Catalog()
    catalog.register(Cone())
    catalog.register(Cylinder())
    catalog.register(ObliqueCylinder())
    catalog.register(DoubleCylinder())
    catalog.register(RidgeCylinder())
    catalog.register(InclinedCylinder())
    catalog.register(SharpCone())
    catalog.register(Cone3())
    catalog.register(Cone4())
    catalog.register(Cone5())
    catalog.register(Cone6())
    catalog.register_composite(Duck())
    catalog.register_composite(Elbow())
    catalog.register(RectangularPipe())
    catalog.register(PolygonPipe())
    catalog.register(FlatOvalPipe())
    catalog.register_composite(RectElbow())
    catalog.register_composite(PolygonElbow())
    catalog.register(Transition1())
    catalog.register(Transition2())
    catalog.register_composite(Tee1())
    catalog.register(CornerCylinder())
    catalog.register_composite(Tee2())
    catalog.register(Run())
    catalog.register(Tap())
    catalog.register(Leg())
    catalog.register_composite(Tee3())
    catalog.register_composite(Tee4())
    catalog.register_composite(Tee5())
    catalog.register_composite(Diffuser())
    return catalog


# Existing probe scripts use the same registry as the interactive commands.
trial_catalog = application_catalog
