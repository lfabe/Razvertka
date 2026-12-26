"""ID 251. Three individually seamed members of equal diameter."""
from dataclasses import replace

from razvertka.composite.model import KitError
from razvertka.composite.round_members import RoundKit
from .geometry import FIELDS,SEAMS,TITLES,solve
from .reader import recover


class Tee1(RoundKit):
    key = 'tee.01'
    group = 'Тройники'
    title = 'Тройник тип 1'
    algorithm = 1
    fields = FIELDS
    prepare = staticmethod(solve)
    recover = staticmethod(recover)

    def form(self,measurement=None):
        from .form import TeeForm
        return TeeForm(self,measurement)

    def suffixes(self,inputs=None):
        return {role:title.lower() for role,title in TITLES.items()}

    def editable_fields(self,role,inputs=None):
        if role == 'root':
            return ('basis',*self.fields)
        if role not in SEAMS:
            raise KitError('UNVERIFIED_LINK','Неизвестное звено тройника.',role)
        return (SEAMS[role],)

    def plan_change(self,inputs,measurements):
        layout = self.prepare(inputs)
        members = []
        for m in layout.members:
            origin = tuple(-measurements[m.role].margin*d for d in m.pose.z)
            members.append(replace(m,pose=replace(m.pose,origin=origin)))
        return replace(layout,members=tuple(members))
