"""Document contract for the transition with the round opening at the top."""
from razvertka.kompas_v24 import tree
from ..shaped import SectionPipe
from .geometry import Transition, Layout


class Transition1(SectionPipe):
    key = 'transition.01'
    group = 'Патрубки'
    title = 'Переходный тип 1'
    role_types = tree.ECCENTRIC_TYPES
    dimensions = tuple(vars(Transition()))
    bases = ('outer',)
    layout = Layout
    defaults = Transition()

    @classmethod
    def geometry(cls,values,basis):
        return cls.layout(Transition(**values))

    @classmethod
    def differences(cls,old,new,basis):
        return {k:(old[k],new[k]) for k in cls.dimensions
                if not abs(new[k]-old[k]) <= (1.e-7 if k=='F' else .001)}

    def same(self,left,right):
        a,b = ({k:getattr(m,k) for k in self.dimensions} for m in (left,right))
        return (left.basis==right.basis and left.fingerprint==right.fingerprint
                and not self.differences(a,b,left.basis))

    def measure(self,context,tree,record):
        from .reader import measure
        return measure(context.session.document,tree,record,self)

    def build(self,context,params,roles):
        from .model import build
        return build(context,params.geometry,roles)

    def form(self,measurement=None):
        from .form import TransitionForm
        return TransitionForm(self,measurement)
