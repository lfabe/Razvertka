"""ID 252. Three perpendicular pipes mitred at one common center."""
from dataclasses import replace
from math import isfinite,sqrt

from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.model import HalfJoint,KitError,Layout,Member,Pose
from razvertka.composite.round_members import check_forward,read_common
from ..cylinder_01.reader import TOL
from ..tee_01.adapter import Tee1
from ..tee_01.geometry import FIELDS,SEAMS,TITLES,parameters
from .leg import CornerCylinder


AXES = ((0.,0.,1.),(0.,-1.,0.),(1.,0.,0.))


class Tee2(Tee1):
    key = 'tee.02'
    title = 'Тройник тип 2'
    fields = tuple(k for k in FIELDS if k!='A')

    def form(self,measurement=None):
        from .form import SpatialForm
        return SpatialForm(self,measurement)

    def prepare(self,inputs):
        v = parameters(inputs,self.fields)
        common = {k:v[k] for k in ('basis','D','s','L')}
        adapter = CornerCylinder()
        members = []
        joints = []
        roles = tuple(SEAMS)
        for i,role in enumerate(roles):
            prev,axis,nxt = AXES[i-1],AXES[i],AXES[(i+1)%3]
            data = dict(common,H=v[f'L{i+1}'],B=v[SEAMS[role]])
            try:
                p = adapter.prepare(data).geometry
            except (ValueError,ArithmeticError) as exc:
                message = str(exc).replace('H',f'L{i+1}').replace('B',SEAMS[role])
                raise KitError('INVALID_INPUT',f'{TITLES[role]}. {message}',role) from exc
            origin = tuple(-p.margin*d for d in axis)
            pose = Pose(origin,tuple(-d for d in prev),nxt,axis)
            members.append(Member(role,adapter.key,data,pose))
            normal = tuple((b-a)/sqrt(2.) for a,b in zip(axis,nxt))
            joints.append(HalfJoint(role,roles[(i+1)%3],(0.,0.,0.),normal,prev,135.))
        return Layout(self.key,v,tuple(members),tuple(joints))

    def recover(self,measured,basis):
        actual,conflicts = read_common(measured,basis,SEAMS,extra=('shift',))
        for i,role in enumerate(SEAMS,1):
            if measured[role].shift+5.<=TOL:
                raise KitError('INCOMPLETE','Недостаточный запас обечайки.',role)
            actual[f'L{i}'] = measured[role].H
        if conflicts:
            raise DimensionConflict(actual,conflicts)
        check_forward(self.prepare(actual),measured)
        return actual

    def plan_change(self,inputs,measurements):
        layout = self.prepare(inputs)
        members = []
        for member in layout.members:
            shift = measurements[member.role].shift
            if not isfinite(shift) or shift+5.<=TOL:
                raise KitError('INCOMPLETE','Проверьте запас обечайки.',member.role)
            pose = member.pose
            origin = pose.point((0.,0.,-shift))
            members.append(replace(member,pose=replace(pose,origin=origin)))
        return replace(layout,members=tuple(members))
