"""Tests for the shared section of two coplanar tee legs."""
from dataclasses import replace
from math import dist
from unittest import TestCase

from razvertka.composite.joints import seam_steps
from razvertka.composite.model import Joint,KitError
from razvertka.elements.tee_01.adapter import Tee1
from razvertka.kompas_v24.assembly import _match_section,_separation
from .test_tee_geometry import V,EDIT


class TeeJoints(TestCase):
    def test_ignore_each_seam_on_the_other_joint(self):
        layout = Tee1().prepare(dict(V,B1=180.,B2=0.))
        j = layout.joints[0]
        full = Joint(j.first,j.second,j.center,j.normal)
        self.assertTrue(seam_steps(layout,full))
        self.assertFalse(seam_steps(layout,j))
        self.assertFalse(seam_steps(layout,j,inner=True))

    def test_cut_a_crossing_lap_at_the_crest(self):
        for angle in (88.,267.):
            layout = Tee1().prepare(dict(V,B1=angle,B2=0.))
            j = layout.joints[0]
            steps = seam_steps(layout,j)
            self.assertTrue(steps)
            self.assertTrue(all(s.role=='leg1' and 90.-1e-8<=s.start<s.end<=270.+1e-8 for s in steps))
            self.assertTrue(any(abs(s.start-90.)<1e-8 or abs(s.end-270.)<1e-8 for s in steps))

    def test_real_pairs_match_and_moved_plane_cannot_pass(self):
        for v in (V,EDIT,dict(V,A=180.)):
            layout = Tee1().prepare(v)
            m = {leg.role:leg.pose for leg in layout.members}
            radii = (v['D']/2,v['D']/2-v['s'])
            for j in layout.joints:
                a,b = m[j.first],m[j.second]
                _match_section(j,a,b,radii,radii)
                wrong = replace(a,origin=tuple(x+.01*y for x,y in zip(a.origin,a.y)))
                self.assertGreater(dist(a.origin,wrong.origin),.001)
                with self.assertRaises(KitError):
                    _match_section(j,wrong,b,radii,radii)
        with self.assertRaises(KitError):
            _separation((0.,.00001),(0.,0.))

    def test_cap_normals_are_unique_and_in_the_correct_half(self):
        from types import SimpleNamespace
        from razvertka.kompas_v24.assembly import _branch_ends,_branch_caps,_local_z
        from razvertka.elements.cylinder_04.adapter import RidgeCylinder
        for a in (90.,110.,180.):
            t = Tee1().prepare(dict(V,A=a))
            for m in t.members:
                p = RidgeCylinder().prepare(dict(m.inputs)).geometry
                z = _branch_ends(t,m,m.pose)
                for x in (-102.,0.,102.):
                    self.assertAlmostEqual(_local_z(m.pose,z[0],x,70.),p.stock)
                    self.assertAlmostEqual(max(_local_z(m.pose,z[k],x,70.) for k in (-1,1)),
                                           p.stock-p.height_at(x))
                def cap(u):
                    return SimpleNamespace(GetNormal=lambda *args:
                        (True,u/(1+u*u)**.5,0.,-1/(1+u*u)**.5))
                left,right = cap(-p.slopes[0]),cap(p.slopes[1])
                caps = _branch_caps(m.pose,z,{1:[object()],-1:[right,left]},m.role)
                self.assertEqual((caps[1],caps[-1]),([right],[left]))
                for bad in ([left],[right],[left,right,cap(5.)]):
                    with self.assertRaises(KitError):
                        _branch_caps(m.pose,z,{1:[object()],-1:bad},m.role)

    def test_split_tangent_arcs_on_both_sides_of_the_crest(self):
        from razvertka.kompas_v24.assembly import _split_arc
        arc = dict(start_deg=20.,sweep_deg=330.,center=(.75,1.))
        points = list(_split_arc(arc,1.,(1.,0.)))
        self.assertEqual(len(points),9)
        self.assertEqual([x>0 for x,_,_ in points[::3]],[True,False,True])
        self.assertEqual(sum(abs(x)<1e-9 for x,_,_ in points),4)
        self.assertEqual([k for x,y,k in points],[1]*3+[-1]*3+[1]*3)

    def test_only_one_cut_borders_a_free_edge_on_the_crest(self):
        from math import degrees
        from razvertka.kompas_v24.assembly import _split_arc
        from razvertka.elements.tee_02.geometry import Corner
        for peak,side in ((135.,-1),(315.,1)):
            p = Corner(200.,230.,2.,6.,peak)
            main = list(_split_arc(p.profile()[0],98.,(1.,1.)))
            x,y,k = main[1]
            self.assertAlmostEqual(x+y,0.)
            self.assertEqual(k,side)
            p = replace(p,seam_angle=peak-degrees(.06))
            lip = list(_split_arc(p.profile()[-1],102.,(1.,1.)))
            x,y,k = lip[-1]
            self.assertAlmostEqual(x+y,0.)
            self.assertEqual(k,-side)
