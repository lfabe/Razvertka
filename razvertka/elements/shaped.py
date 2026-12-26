"""Common native document contract for pipes with a fixed cross section and two trims."""
from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from .cylinder_01.adapter import _number
from .section import TOL


class SectionPipe:
    group = 'Патрубки'
    algorithm = 1
    role_types = tree.SECTION_TYPES

    def prepare(self, inputs):
        if type(inputs) is not dict or inputs.keys() != {'basis', *self.dimensions}:
            raise ValueError('Укажите все размеры сечения, срезов и шва.')
        basis = inputs['basis']
        if basis not in ('inner','outer'):
            raise ValueError('Укажите базу размеров сечения.')
        values = {key: _number(inputs[key],key) for key in self.dimensions}
        geometry = self.geometry(values,basis)
        lap = values.pop('L')
        return Prepared(dict(basis=basis,**values),dict(mode='lap',width=lap),dict(kFactor=.5),geometry)

    def unpack(self, record):
        if (record.features.keys()!=self.role_types.keys() or record.sheet!={'kFactor':.5}
                or record.input.keys()!={'basis',*self.dimensions}-{'L'}
                or record.seam.keys()!={'mode','width'} or record.seam['mode']!='lap'):
            raise ValueError('Проверьте запись патрубка.')
        values = dict(record.input,L=record.seam['width'])
        if any(type(values[k]) not in (float,int) for k in self.dimensions):
            raise ValueError('Вместо размеров патрубка записаны нечисловые значения.')
        return self.prepare(values)

    def inspect_tree(self, doc, record):
        return tree.inspect_tree(doc,record)

    def build(self, context, params, roles):
        from .section_model import build
        return build(context, params.geometry, roles, self)

    def verify(self, context, roles, params):
        if roles.keys()!=self.role_types.keys():
            raise ValueError('Не подтверждены операции патрубка.')
        if context.before and context.before.roles!=tuple(sorted((k,v.Reference) for k,v in roles.items())):
            raise ValueError('Изменились ссылки на операции патрубка.')

    def same(self, left, right):
        return left.basis==right.basis and all(
            abs(getattr(left,k)-getattr(right,k))<=TOL for k in (*self.dimensions,'shift'))

    def matches(self, actual, params):
        expected = dict(params.input,L=params.seam['width'])
        return actual.basis==expected['basis'] and all(
            abs(getattr(actual,k)-expected[k])<=TOL for k in self.dimensions)
