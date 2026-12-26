"""Composite elbow with two ends and a fixed set of individually editable sectors."""
from razvertka.composite.model import KitError
from razvertka.composite.round_members import RoundKit, with_shifts
from .geometry import DIMENSIONS, roles, seams, solve, titles
from .reader import recover


class Elbow(RoundKit):
    key = 'elbow.01'
    group = 'Отводы'
    title = 'Отвод составной тип 1'
    algorithm = 1

    def form(self, measurement=None):
        from .form import ElbowForm
        return ElbowForm(self, measurement)

    prepare = staticmethod(solve)
    recover = staticmethod(recover)

    def suffixes(self, inputs):
        return titles(inputs['m'])

    def editable_fields(self, role, inputs):
        names = seams(inputs['m'])
        if role == 'root':
            return ('basis', 'm', *DIMENSIONS, *names.values())
        if role not in names:
            raise KitError('UNVERIFIED_LINK', 'Неизвестное звено отвода.', role)
        return (names[role],)

    def plan_change(self, inputs, measurements):
        layout = solve(inputs)
        order = roles(layout.inputs['m'])
        if set(order) != measurements.keys():
            raise KitError('INVALID_INPUT', 'Для другого числа секторов создайте новый комплект.')
        return with_shifts(layout, {r: measurements[r].shift for r in order[1:-1]})
