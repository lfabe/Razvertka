"""Independent reference dimensions and contact of the rectangular pipe (231)."""
from dataclasses import replace
import math
from unittest import TestCase

from razvertka.elements.shaped_rect.geometry import Rectangle


class RectangleGeometry(TestCase):
    def setUp(self):
        self.p = Rectangle(A=200., B=160., H=300., s=2., L=6., Rv=8., P=0., C1=15., C2=10.)

    def test_nominal(self):
        p = self.p
        self.assertAlmostEqual(p.blank_length, 702.9836788525491)
        self.assertAlmostEqual(p.height_at(-100.), 300.)
        self.assertAlmostEqual(p.height_at(-99.), 299.5557238268604)
        self.assertAlmostEqual(p.height_at(100.), 211.14476537208247)
        self.assertAlmostEqual(p.low, 210.25621302580328)
        self.assertEqual(p.contact(0.), (100., 0.))
        self.assertEqual(p.contact(1.), (100., 6.))
        self.assertEqual(len(p.profile()), 12)

    def test_profile_is_tangent_at_both_surfaces(self):
        for dims in ({}, dict(s=1.2,L=9.,P=30.,C1=0.,C2=0.,Rv=4.),
                     dict(s=3.,P=-35.,Rv=25.,C1=-10.,C2=25.)):
            p = replace(self.p, **dims)
            curve = p.profile()
            self.assertEqual(sum(x.arc for x in curve), 6)
            for depth in (0.,p.s/2,p.s):
                for a,b in zip(curve,curve[1:]):
                    self.assertLess(math.dist(a.point(1.,depth),b.point(0.,depth)),1.e-9)
                    self.assertLess(math.dist(a.tangent(1.),b.tangent(0.)),1.e-9)
                self.assertAlmostEqual(curve[1].radius_at(depth), p.Rv+p.s-depth)
                self.assertAlmostEqual(curve[-3].radius_at(depth), 2*p.s+depth)
                self.assertAlmostEqual(curve[-2].radius_at(depth), 3*p.s-depth)
            self.assertAlmostEqual(sum(x.length(p.s/2) for x in curve),p.blank_length)
            for i in range(41):
                t = i/40
                a = curve[0].point(t*p.L/curve[0].length())
                b = curve[-1].point(t,p.s)
                self.assertLess(math.dist(a,b),1.e-9)
                self.assertLess(math.dist(a,p.contact(t)),1.e-9)
                self.assertAlmostEqual(p.height_at(a[0]), p.height_at(p.A/2))

    def test_stock_and_trim_include_the_lip_and_signed_angles(self):
        for a,b in [(0.,0.), (0.,23.), (-15.,5.), (17.,-17.), (-19.,-20.), (30.,25.)]:
            p = replace(self.p, C1=a, C2=b)
            lengths = []
            for piece in p.profile():
                for depth in (0., p.s):
                    for i in range(11):
                        x,_ = piece.point(i/10,depth)
                        lo,hi = p.limits(x)
                        self.assertTrue(0 < lo < hi < p.stock)
                        expected = 300.-(100.+x)*(math.tan(math.radians(a))+math.tan(math.radians(b)))
                        self.assertAlmostEqual(hi-lo, expected)
                        lengths.append(hi-lo)
            self.assertAlmostEqual(p.low,min(lengths))
            for top in (False,True):
                contour = p.contour(top)
                self.assertEqual(len(contour),4)
                for x,y,z in contour[:2]:
                    self.assertGreater(abs(x),p.A/2+p.s)
                    self.assertEqual(y,0.)
                    self.assertAlmostEqual(z,p.limits(x)[int(top)])
                for _,_,z in contour[2:]:
                    # Cut=False retains material inside the contour.
                    self.assertTrue(z<0. if top else z>p.stock)

    def test_rejects_cut_through_lip_and_seam_on_a_bend(self):
        for args in (dict(A=20.),dict(B=20.),dict(s=0.),dict(Rv=0.),dict(H=0.),
                     dict(L=0.),dict(P=-64.),dict(P=64.),dict(P=65.),dict(P=-66.),
                     dict(L=70.),dict(P=True),dict(C1=float('nan')),dict(C2=float('inf')),
                     dict(C1=90.),dict(C2=-90.),dict(H=201.,C1=45.,C2=0.)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                replace(self.p, **args)

    def test_slender_valid_wall_and_near_corner_clearance(self):
        for p in [replace(self.p,P=63.),replace(self.p,P=-63.),replace(self.p,H=204.,C1=45.,C2=0.)]:
            self.assertGreater(p.low,.001)
            self.assertGreater(min(piece.length() for piece in p.profile()),.001)
