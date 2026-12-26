"""ID 222. Available to kit commands only after catalogue acceptance."""
from razvertka.composite.model import KitError, Layout
from razvertka.composite.round_members import RoundKit
from .geometry import _FIELDS, solve
from .reader import SEAMS, recover, with_shift


class Duck(RoundKit):
    key = 'transition.02'
    group = 'Патрубки'
    title = 'Утка'
    algorithm = 1

    def form(self, measurement=None):
        from .form import DuckForm
        return DuckForm(self, measurement)

    def prepare(self, inputs: dict) -> Layout:
        return solve(inputs)

    def suffixes(self, inputs=None) -> dict[str, str]:
        return {'left': 'левое звено', 'middle': 'среднее звено', 'right': 'правое звено'}

    def recover(self, measured: dict, basis: str) -> dict:
        return recover(measured, basis)

    def editable_fields(self, role: str, inputs=None) -> tuple[str, ...]:
        if role == 'root':
            return ('basis', *_FIELDS)
        if role not in SEAMS:
            raise KitError('UNVERIFIED_LINK', 'Неизвестная роль звена.', role)
        return (SEAMS[role],)

    def plan_change(self, inputs, measurements):
        return with_shift(self.prepare(inputs), measurements['middle'].shift)
