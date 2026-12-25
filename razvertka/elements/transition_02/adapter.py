"""ID 222. Available to kit commands only after catalogue acceptance."""
from razvertka.composite.model import Layout
from .geometry import solve


class Duck:
    key = 'transition.02'
    group = 'Патрубки'
    title = 'Утка'
    algorithm = 1

    def prepare(self, inputs: dict) -> Layout:
        return solve(inputs)

    def suffixes(self) -> dict[str, str]:
        return {'left': 'левое звено', 'middle': 'среднее звено', 'right': 'правое звено'}
