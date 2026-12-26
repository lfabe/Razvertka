"""Common native document contract for pipes with a fixed cross section and two trims."""
from razvertka.catalog import Prepared
from razvertka.kompas_v24 import tree
from .cylinder_01.adapter import _number
from .section import TOL


class SectionPipe:
    group = 'Патрубки'
    algorithm = 1
    role_types = tree.SECTION_TYPES
    bases = ('outer','inner')

    @staticmethod
    def dimension(p, name, basis):
        value = getattr(p, name)
        return value-2*p.s if name in ('A','B') and basis=='inner' else value

    def prepare(self, inputs):
        if type(inputs) is not dict or inputs.keys() != {'basis', *self.dimensions}:
            raise ValueError('Укажите все размеры сечения, срезов и шва.')
        basis = inputs['basis']
        if basis not in self.bases:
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

    @classmethod
    def differences(cls, old, new, basis):
        changes = {k:(old[k],new[k]) for k in cls.dimensions if not abs(old[k]-new[k])<=TOL}
        a, b = (cls.geometry({k:values[k] for k in cls.dimensions}, basis) for values in (old,new))
        # Apply the linear tolerance even for a very small angular change.
        span = max(a.A+a.s, b.A+b.s)
        for key, first, second in zip(('C1','C2'), a.slopes, b.slopes):
            if span*abs(first-second)>TOL:
                changes[key] = old[key],new[key]
        if not changes:
            # Small, simultaneous changes of width, height and angle can add up.
            def rim(p):
                return tuple(x-p.datum for x in p.limits(p.A/2+p.s))
            if any(abs(x-y)>TOL for x,y in zip(rim(a),rim(b))):
                changes = {k:(old[k],new[k]) for k in cls.dimensions if old[k]!=new[k]}
        return changes

    def same(self, left, right):
        if left.basis!=right.basis or not abs(left.shift-right.shift)<=TOL:
            return False
        a,b = ({k:getattr(m,k) for k in self.dimensions} for m in (left,right))
        return not self.differences(a,b,left.basis)

    def matches(self, actual, params):
        expected = dict(params.input,L=params.seam['width'])
        values = {k:getattr(actual,k) for k in self.dimensions}
        return actual.basis==expected['basis'] and not self.differences(expected,values,actual.basis)
