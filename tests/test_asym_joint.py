"""Actual shifted cuts, joint plane and individual seam editing on tee 255."""
from dataclasses import replace
from math import cos,dist,hypot,radians,sin
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest import TestCase

from razvertka.composite.inspect import KitSnapshot,validate_change
from razvertka.composite.model import KitError
from razvertka.composite.records import element_for
from razvertka.elements.tee_04.adapter import Leg
from razvertka.elements.tee_04.reader import read_planes
from razvertka.elements.tee_05.adapter import Tee5
from razvertka.elements.tee_05.joint import check_positions,profiles
from .asym_cases import unequal,shifted
from .test_fork import dimensions,section
from .test_fork_reader import sketch


def capture(v):
    e = Tee5()
    t = e.prepare(v)
    placements = {m.role:m for m in t.members}
    measured = {m.role:dimensions(m) for m in t.members}
    return KitSnapshot(t,{},measured,placements,{},'inclined',t.inputs,{},{},{},Path('trial'),e)


class AsymmetricAssembly(TestCase):
    def test_persisted_type_and_notices(self):
        self.assertIsInstance(element_for('tee.05',1),Tee5)
        self.assertEqual(Tee5.titles['inclined'],Leg.member_titles['inclined'])
        self.assertNotEqual(Leg.member_titles['central'],Leg.member_titles['inclined'])

    def test_read_actual_contours_and_bases(self):
        for v in (unequal(),shifted(),dict(unequal(),basis='inner')):
            layout = Tee5().prepare(v)
            for m in layout.members:
                p = replace(section(m),shift=.85)
                shell = Obj(radius=p.diameter/2,slope=p.k,thickness=p.thickness,
                            radius_at=p.radius,height=p.stock)
                low = sketch(p.contour(False))
                high = sketch(p.contour(True))
                d = read_planes(low[::-1],[(b,a) for a,b in high],shell,p.seam)
                self.assertAlmostEqual(d['D'],p.bottom)
                self.assertAlmostEqual(d['d'],p.top)
                for k in ('H','C1','C2','B','X'):
                    self.assertAlmostEqual(d[k],m.inputs[k])

    def test_real_contact_and_inside_step_are_distinct(self):
        for v,ref in ((unequal(),.245905),(shifted(),.121356),
                      (dict(unequal(),Lp=400.,dp=160.),0.)):
            t = Tee5().prepare(v)
            members = {m.role:m for m in t.members}
            params = check_positions(t,members)
            outer,inner = profiles(params,members)
            self.assertEqual(len(outer),129)
            self.assertEqual(len(inner),129)
            self.assertLess(max(dist(a,b) for a,b in outer),1e-8)
            self.assertAlmostEqual(max(dist(a,b) for a,b in inner),ref,places=5)
            center = t.joints[0].center
            normal = t.joints[0].normal
            angle = radians(v['Ar'])
            for outside,inside in zip(outer,inner):
                for a,b in zip(outside,inside):
                    self.assertGreater(dist(a,center)-dist(b,center),v['s']-.001)
                for surface,points in enumerate((outside,inside)):
                    for role,(x,y,z) in zip(('central','inclined'),points):
                        self.assertAlmostEqual((x-center[0])*normal[0]+z*normal[2],0.)
                        self.assertGreaterEqual(z,-.001)
                        p = params[role]
                        u,w = ((-x,z) if role=='central' else
                               (x*cos(angle)+z*sin(angle),-x*sin(angle)+z*cos(angle)))
                        w += (center[0]*sin(angle) if role=='inclined' else 0.)
                        self.assertAlmostEqual(hypot(u,y),p.bottom/2-p.k*w-surface*p.step)

    def test_real_origins_with_individual_stock_shifts(self):
        e = Tee5()
        before = capture(shifted())
        before.measurements['central'].shift = 4.
        before.measurements['inclined'].shift = -1.25
        for entry in before.measurements.values():
            entry.stock += entry.shift
        layout = e.plan_change(shifted(),before.measurements)
        poses = {m.role:m for m in layout.members}
        ps = check_positions(layout,poses)
        self.assertAlmostEqual(ps['inclined'].shift,-1.25)
        bad = replace(poses['inclined'].pose,origin=(0.,0.,0.))
        with self.assertRaises(KitError):
            check_positions(layout,dict(poses,inclined=Obj(pose=bad)))
        with self.assertRaises(KitError):
            check_positions(replace(layout,joints=()),poses)
        with self.assertRaises(KitError):
            check_positions(replace(layout,inputs=unequal()),poses)

    def test_own_seam_moves_only_the_active_occurrence(self):
        start = capture(unequal())
        first,second = validate_change(start,dict(B2=205.)).members
        self.assertEqual(first.pose,start.placements['central'].pose)
        self.assertEqual(second.pose.origin,start.placements['inclined'].pose.origin)
        self.assertEqual(second.pose.z,start.placements['inclined'].pose.z)
        self.assertNotEqual(second.pose.x,start.placements['inclined'].pose.x)
        for bad in (dict(B1=205.),dict(unequal(),dp=158.),dict(B2=40.)):
            with self.assertRaises(KitError):
                validate_change(start,bad)
