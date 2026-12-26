"""Trace actual edges rather than the infinite planes of a conical fork."""
from dataclasses import replace
import math
from types import SimpleNamespace as Obj
from unittest import TestCase

from razvertka.composite.model import KitError
from razvertka.elements.tee_04.adapter import Tee4
from razvertka.elements.tee_04.joint import check_positions,joint_points
from .fork_cases import symmetric,turned
from .test_fork import section,dimensions


class ForkJoint(TestCase):
    def test_common_edge_both_skins_and_world_planes(self):
        for v in (symmetric(),turned(),dict(symmetric(),Ar=45.,B2=165.)):
            t = Tee4().prepare(v)
            for inner in (True,False):
                edges = []
                for m in t.members:
                    p = section(m)
                    edge = [m.pose.point(pt) for pt in joint_points(p,inner)]
                    self.assertGreaterEqual(len(edge),65)
                    edges.append(edge)
                    a = math.radians(v['Ar'])
                    r = p.bottom/2-inner*p.step
                    for x,y,z in edge:
                        self.assertAlmostEqual(x,0.)
                        self.assertGreaterEqual(z,-1e-9)
                        self.assertAlmostEqual(math.hypot(y,z*math.sin(a)),r-z*p.k*math.cos(a))
                    self.assertAlmostEqual(max(z for x,y,z in edge),r/(math.sin(a)+p.k*math.cos(a)))
                self.assertLess(max(map(math.dist,edges[0],reversed(edges[1]))),1e-8)

    def test_different_allowances_are_physical_and_swapped_poses_are_rejected(self):
        e = Tee4()
        t = e.prepare(turned())
        old = {m.role:dimensions(m) for m in t.members}
        old['left'].shift = 2.25
        old['right'].shift = -1.2
        for value in old.values():
            value.stock += value.shift
        layout = e.plan_change(turned(),old)
        poses = {m.role:Obj(pose=m.pose) for m in layout.members}
        params = check_positions(layout,poses)
        for m in layout.members:
            p = params[m.role]
            self.assertAlmostEqual(p.shift,old[m.role].shift)
            self.assertLess(math.dist(m.pose.point((0.,0.,p.datum)),(0.,0.,0.)),1e-8)
        with self.assertRaises(KitError):
            check_positions(layout,{'right':poses['left'],'left':poses['right']})
        left = layout.members[0]
        incorrect = replace(left.pose,origin=(0.,0.,0.))
        with self.assertRaises(KitError):
            check_positions(layout,dict(poses,left=Obj(pose=incorrect)))
        with self.assertRaises(KitError):
            check_positions(replace(layout,inputs=dict(turned(),Ar=40.)),poses)
