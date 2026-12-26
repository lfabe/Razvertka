"""Contact between real, placed components must be stricter than a display tolerance."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from razvertka.composite.model import KitError
from razvertka.elements.tee_03.adapter import Tee3
from razvertka.elements.tee_03.joint import check_positions,check_tool
from razvertka.elements.tee_03.legs import Run,Tap
from .branch_cases import inset,seated


class Joints(TestCase):
    def test_reject_inward_movement_or_inconsistent_radius(self):
        for v in (inset(),seated(),dict(seated(),A=90.)):
            layout = Tee3().prepare(v)
            pieces = {m.role:m for m in layout.members}
            check_positions(layout,pieces)
            a,b = layout.members
            moved = replace(b.pose,origin=b.pose.point((0.,0.,.0005)))
            with self.assertRaises(KitError):
                check_positions(layout,dict(pieces,tap=replace(b,pose=moved)))
            bad = replace(a,inputs=dict(a.inputs,Q=a.inputs['Q']+.02))
            with self.assertRaises(KitError):
                check_positions(replace(layout,members=(bad,b)),pieces)

    def test_two_radial_normals_confirm_axis_and_tool_location(self):
        for e,m in zip((Run(),Tap()),Tee3().prepare(inset()).members):
            p = e.prepare(dict(m.inputs)).geometry
            def surface(delta=0.,axis=False):
                def normal(t,v):
                    if axis:
                        return (True,*p.axis)
                    return (True,0.,1.,0.) if t<1 else (True,p.b,0.,-p.sign*p.a)
                return SimpleNamespace(IsCylinder=True, Radius=p.cutter, GetNormal=normal,
                    GetPoint=lambda u,v:(True,0.,p.axis_point[1]+p.cutter+delta,p.station))
            self.assertTrue(check_tool(p,surface()))
            self.assertFalse(check_tool(p,surface(.02)))
            self.assertFalse(check_tool(p,surface(axis=True)))
