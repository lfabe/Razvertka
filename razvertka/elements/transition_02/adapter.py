"""ID 222. Available to kit commands only after catalogue acceptance."""
from razvertka.composite.model import KitError, Layout
from .geometry import _FIELDS, solve
from .reader import SEAMS, recover, with_shift


class Duck:
    key = 'transition.02'
    group = 'Патрубки'
    title = 'Утка'
    algorithm = 1

    def form(self, measurement=None):
        from .form import DuckForm
        return DuckForm(self, measurement)

    def prepare(self, inputs: dict) -> Layout:
        return solve(inputs)

    def suffixes(self) -> dict[str, str]:
        return {'left': 'левое звено', 'middle': 'среднее звено', 'right': 'правое звено'}

    def recover(self, measured: dict, basis: str) -> dict:
        return recover(measured, basis)

    def editable_fields(self, role: str) -> tuple[str, ...]:
        if role == 'root':
            return ('basis', *_FIELDS)
        if role not in SEAMS:
            raise KitError('UNVERIFIED_LINK', 'Неизвестная роль звена.', role)
        return (SEAMS[role],)

    @staticmethod
    def requires_sync(origin, measurements):
        return any(set(m.changes) - ({'B'} if role == origin else set())
                   for role, m in measurements.items())

    def plan_change(self, inputs, measurements):
        return with_shift(self.prepare(inputs), measurements['middle'].shift)

    @staticmethod
    def moved(actual, expected, layout):
        import math
        length = layout.inputs['L3']
        points = ((0., 0., 0.), (length, 0., 0.), (0., length, 0.), (0., 0., length))
        # A displacement under the dimensional tolerance can still penetrate
        # the adjacent shell. Ignore only the noise of a rigid transformation.
        return any(math.dist(actual.point(p), expected.point(p)) > 1e-8 for p in points)
