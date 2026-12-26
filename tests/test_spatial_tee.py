"""Directions, material heights, half-rims and practical edit limits for ID 252."""
from dataclasses import replace
from math import cos,dist,radians,sin,sqrt,sumprod
from unittest import TestCase

from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.joints import seam_steps
from razvertka.composite.model import KitError
from razvertka.composite.records import element_for
from razvertka.elements.tee_02.adapter import Tee2
from razvertka.elements.tee_02.leg import CornerCylinder
from razvertka.elements.tee_02.reader import Measurement
from razvertka.kompas_v24.assembly import _branch_ends,_local_z,_match_section
from .tee_cases import tee2,changed2


def readings():
    return {m.role:Measurement(**m.inputs,shift=i-1.,unfolded=False,changes={},errors={})
            for i,m in enumerate(Tee2().prepare(tee2()).members)}


class SpatialTee(TestCase):
    def test_frames_are_right_handed_with_correct_individual_lengths(self):
        t = Tee2().prepare(tee2())
        self.assertIsInstance(element_for(t.key,1),Tee2)
        self.assertEqual([m.role for m in t.members],['leg1','leg2','leg3'])
        self.assertEqual(len(t.joints),3)
        for leg,free in zip(t.members,((0.,0.,230.),(0.,-260.,0.),(310.,0.,0.))):
            self.assertEqual(leg.key,'tee.02.leg')
            p = CornerCylinder().prepare(dict(leg.inputs)).geometry
            self.assertEqual(leg.pose.point((0.,0.,p.stock)),free)
            self.assertEqual(leg.pose.point((0.,0.,107.)),(0.,0.,0.))
            x,y = leg.pose.x,leg.pose.y
            cross = (x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0])
            self.assertEqual(cross,leg.pose.z)
            ends = _branch_ends(t,leg,leg.pose)
            for u,v in ((-98.,20.),(15.,99.),(100.,-50.),(0.,-100.)):
                levels = [_local_z(leg.pose,ends[k],u,v) for k in (-1,1)]
                self.assertAlmostEqual(levels[0],107.-u)
                self.assertAlmostEqual(levels[1],107.+v)
                self.assertAlmostEqual(max(levels),p.stock-p.height_at(u,v))

    def test_ellipses_agree_on_both_layers_and_at_each_crest(self):
        t = Tee2().prepare(tee2())
        for i,j in enumerate(t.joints):
            a,b,c = [t.members[k%3] for k in (i,i+1,i+2)]
            self.assertEqual((a.role,b.role),(j.first,j.second))
            self.assertEqual(j.across,c.pose.z)
            _match_section(j,a.pose,b.pose,(100.,98.),(100.,98.))
            for phi in (135.,160.,180.,250.,270.,301.,315.):
                for r in (98.,100.,102.):
                    q,w = -r*cos(radians(phi)),r*sin(radians(phi))
                    expected = tuple(q*(x+y)+w*z for x,y,z in zip(a.pose.z,b.pose.z,c.pose.z))
                    self.assertAlmostEqual(sumprod(expected,j.normal),0.)
                    for member,x,y in ((a,-w,q),(b,-q,w)):
                        z = 107.+max(-x,y)
                        self.assertLess(dist(member.pose.point((x,y,z)),expected),1e-8)

    def test_a_seam_crossing_the_crest_cannot_warn_on_the_whole_ellipse(self):
        for i in range(3):
            v = tee2()
            v['B'+str(i+1)] = 133.
            v['B'+str((i+1)%3+1)] = 90.
            t = Tee2().prepare(v)
            j = t.joints[i]
            steps = seam_steps(t,j)
            self.assertTrue(steps)
            self.assertTrue(all(s.role==j.first and 135.-1e-8<=s.start<s.end<=315.+1e-8 for s in steps))
            self.assertTrue(any(abs(s.start-135.)<1e-8 or abs(s.end-315.)<1e-8 for s in steps))
            with self.assertRaises(KitError):
                seam_steps(t,replace(j,across=j.normal))

    def test_measurements_survive_diameter_changes(self):
        e = Tee2()
        m = readings()
        m['leg2'] = replace(m['leg2'],basis='inner',D=196.,B=81.,H=291.)
        self.assertEqual(e.recover(m,'outer'),dict(tee2(),B2=81.,L2=291.))
        t = e.plan_change(changed2(),m)
        for i,leg in enumerate(t.members):
            self.assertEqual(e.editable_fields(leg.role),(f'B{i+1}',))
            self.assertLess(dist(leg.pose.point((0.,0.,116.5+i-1.)),(0.,0.,0.)),1e-9)
        self.assertEqual(set(e.editable_fields('root')),set(tee2()))
        m['leg3'] = replace(m['leg3'],D=201.)
        with self.assertRaises(DimensionConflict):
            e.recover(m,'outer')
        for change in (dict(shift=-5.),dict(shift=float('nan')),dict(shift=None),dict(unfolded=True)):
            bad = readings()
            bad['leg2'] = replace(bad['leg2'],**change)
            with self.assertRaises(KitError):
                e.recover(bad,'outer')
        for change in (dict(A=90.),dict(B1=360.),dict(L2=100.),dict(L=0.),dict(s=-1.)):
            with self.assertRaises(KitError):
                e.prepare(dict(tee2(),**change))
