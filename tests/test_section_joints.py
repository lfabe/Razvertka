"""Linear positions of jogged lips and reflected profiles in a mitre plane."""
from dataclasses import replace
import math
from unittest import TestCase

from razvertka.composite.joints import seam_steps
from razvertka.composite.model import KitError
from razvertka.elements.elbow_02.adapter import RectElbow
from razvertka.kompas_v24.assembly import _ends, _local_z, _match_section
from tests.section_elbow_cases import measured, nominal, change


class SectionJoints(TestCase):
    def setUp(self):
        self.e = RectElbow()
        self.layout = self.e.prepare(nominal())

    def test_free_ends_include_shifts_and_end_lengths(self):
        data = change(change(measured(self.layout),'inlet',shift=12.),'outlet',shift=-2.)
        layout = self.e.plan_change(nominal(),data)
        for member in layout.members:
            p = self.e.pipe.prepare(dict(member.inputs)).geometry
            p = replace(p,shift=data[member.role].shift)
            ends = _ends(layout,member,member.pose,p)
            for x in (-p.A/2,0.,p.A/2+p.s):
                for side,z in zip((-1,1),p.limits(x)):
                    self.assertAlmostEqual(_local_z(member.pose,ends[side],x,17.),z)

    def test_reflected_frames_and_profile_dimensions(self):
        joint = self.layout.joints[0]
        a,b = [m.pose for m in self.layout.members[:2]]
        shape = (100.,80.,8.,2.)
        _match_section(joint,a,b,shape,shape)
        for target in ((100.,80.,7.,2.),(100.,80.,8.,2.01),(100.,80.,8.),(80.,100.,8.,2.)):
            with self.assertRaises(KitError):
                _match_section(joint,a,b,shape,target)
        flipped = replace(b,x=tuple(-u for u in b.x),y=tuple(-u for u in b.y))
        with self.assertRaises(KitError):
            _match_section(joint,a,flipped,shape,shape)

    def test_compare_actual_axes_with_each_other_in_the_joint_plane(self):
        joint = self.layout.joints[0]
        a,b = [m.pose for m in self.layout.members[:2]]
        shape = (100.,80.,8.,2.)
        def move(p,dy,dz):
            return replace(p,origin=p.point((0.,dy,dz)))
        # A change of axial stock must not be mistaken for a transverse shift.
        _match_section(joint,move(a,.0009,12.),move(b,.0009,-4.),shape,shape)
        _match_section(joint,move(a,.0004,0.),move(b,-.0004,0.),shape,shape)
        for dims in (shape,(100.,98.)):
            with self.subTest(dims=dims),self.assertRaises(KitError):
                _match_section(joint,move(a,.0009,0.),move(b,-.0009,0.),dims,dims)

    def test_linear_steps_for_overlapping_ramps(self):
        layout = self.e.prepare(nominal(P2=2.))
        joint = layout.joints[0]
        scale = 1/math.cos(math.radians(15.))
        # The maximum lies where the two transition arcs have equal slope.
        for inner in (True,False):
            self.assertEqual(seam_steps(self.layout,joint,inner=inner),())
            steps = seam_steps(layout,joint,inner=inner)
            self.assertEqual(len(steps),2)
            self.assertEqual(steps[0].role,'sector01' if inner else 'inlet')
            self.assertEqual(steps[1].role,'inlet' if inner else 'sector01')
            self.assertEqual((steps[0].start,steps[0].end),(-6.,0. if inner else 2.))
            self.assertEqual((steps[1].start,steps[1].end),(0.,2.) if inner else (6.,8.))
            self.assertAlmostEqual(steps[0].height,(math.sqrt(100.-16.)-8.)*scale)
            self.assertAlmostEqual(steps[1].height,2.*scale)

    def test_disjoint_seams_and_short_lip(self):
        for width in (1.,6.):
            layout = self.e.prepare(nominal(P1=14.,P2=-4.,L=width))
            for inner in (True,False):
                a,b = seam_steps(layout,layout.joints[0],inner=inner)
                self.assertEqual(a.role,'inlet' if inner else 'sector01')
                self.assertEqual((a.start,a.end),(-10.,-4. if inner else -4.+width))
                self.assertEqual((b.start,b.end),(8.,14. if inner else 14.+width))
                self.assertAlmostEqual(a.height,2./math.cos(math.radians(15.)))
                self.assertAlmostEqual(b.height,a.height)

    def test_two_layers_and_both_lip_edges_must_reach_the_rim(self):
        from types import SimpleNamespace as NS
        from razvertka.kompas_v24.assembly import _straight_profile
        layout = self.layout
        m = layout.members[0]
        p = self.e.pipe.prepare(dict(m.inputs)).geometry
        ends = _ends(layout,m,m.pose,p)

        def face(points,normal,radius):
            def distance(x,y,z):
                return min(math.dist((x,y),q) for q in points)
            return NS(Radius=radius,GetNormal=lambda *_:(True,*normal,0.),GetDistanceToPoint=distance)

        walls,sides = [],[]
        profile = p.profile()
        for piece in profile:
            for depth in (0.,p.s):
                x,y = piece.tangent(.5)
                normal = (-y,x) if depth else (y,-x)
                radius = piece.radius_at(depth) if piece.arc else 0.
                (walls if piece.arc else sides).append(face(
                    [piece.point(t,depth) for t in (0.,.25,.5,.75,1.)],normal,radius))
        for piece,t,normal in ((profile[0],0.,(0.,-1.)),(profile[-1],1.,(0.,1.))):
            sides.append(face([piece.point(t,p.s*d) for d in (0.,.5,1.)],normal,0.))
        cap = NS(GetDistanceToPoint=lambda *_:0.)
        def verify():
            _straight_profile(m.pose,ends,p,walls[:],sides[:],{-1:[cap],1:[cap]},m.role)
        verify()
        for f in (walls[0],sides[0],sides[-1],cap):
            initial = f.GetDistanceToPoint
            f.GetDistanceToPoint = lambda *args: .01
            with self.assertRaises(KitError):
                verify()
            f.GetDistanceToPoint = initial
