"""Check a regular polyhedral tube against independent reference dimensions."""
import math
from unittest import TestCase

from razvertka.elements.shaped_polygon.geometry import Polygon, apothem


def polygon(**kw):
    default = dict(Rm=100.,n=6,H=300.,Rv=8.,s=2.,L=6.,P=0.,C1=15.,C2=10.)
    return Polygon(**dict(default,**kw))


class PolygonGeometry(TestCase):
    def test_ideal_corner_radii_are_distinct_from_sheet_and_fold(self):
        p = polygon()
        self.assertEqual(p.Rm,100.)
        self.assertAlmostEqual(p.Rb,115.47005383792515)
        self.assertAlmostEqual(apothem(p.n,p.Rb,'circumscribed'),100.)
        self.assertEqual(apothem(p.n,p.Rm,'inscribed'),100.)
        self.assertAlmostEqual(p.blank_length,686.5219695773449)
        self.assertAlmostEqual(p.A,200.)
        self.assertAlmostEqual(p.B,227.84609690826526)
        self.assertAlmostEqual(p.low,210.25621302580328)
        self.assertAlmostEqual(p.height_at(-99.),299.5557238268604)
        self.assertAlmostEqual(p.profile()[0].length(),51.96152422706631)
        self.assertAlmostEqual(p.profile()[1].radius_at(2.),8.)
        self.assertAlmostEqual(p.profile()[1].radius_at(1.),9.)
        self.assertAlmostEqual(p.range_p[1],45.96152422706631)
        self.assertAlmostEqual(p.range_p[0],-45.96152422706631)
        self.assertEqual(len(p.profile()),16)
        self.assertAlmostEqual(polygon(n=4).blank_length,782.983678852549)
        self.assertAlmostEqual(polygon(n=8).blank_length,659.451208669806)

    def test_rounding_tangent_and_flat_pattern(self):
        for n in range(4,65,2):
            p = polygon(n=n,Rm=220.,P=-1.,s=1.5,L=7.,Rv=6.,C1=-12.,C2=6.)
            curve = p.profile()
            self.assertEqual(len(curve),2*n+4)
            self.assertEqual(sum(seg.arc for seg in curve),n+2)
            self.assertEqual(p.contact(0.),(220.,-1.))
            self.assertEqual(p.contact(1.),(220.,6.))
            for depth in (0.,p.s/2,p.s):
                for first,second in zip(curve,curve[1:]):
                    self.assertLess(math.dist(first.point(1.,depth),second.point(0.,depth)),1.e-8)
                    self.assertLess(math.dist(first.tangent(1.),second.tangent(0.)),1.e-8)
            for i,segment in enumerate(curve[:-3]):
                if segment.arc:
                    self.assertAlmostEqual(segment.sweep,math.tau/n)
                else:
                    x,y = segment.point(.5,p.s/2)
                    theta = i*math.pi/n
                    self.assertAlmostEqual(x*math.cos(theta)+y*math.sin(theta),219.25)
            for i in range(41):
                t = i/40
                self.assertLess(math.dist(curve[0].point(t*p.L/curve[0].length()),
                                          curve[-1].point(t,p.s)),1.e-8)
            half = (p.Rm-p.s-p.Rv)*math.tan(math.pi/n)
            expected = 2*n*half+math.tau*(p.Rv+p.s/2)+p.L+p.s*(5*math.acos(.8)-3.)
            self.assertAlmostEqual(p.blank_length,expected)
            for segment in curve:
                for t in (0.,.5,1.):
                    x,y = segment.point(t)
                    self.assertLessEqual(abs(y),p.B/2+1.e-8)
                    a,b = p.limits(x)
                    self.assertTrue(0 < a < b < p.stock)

    def test_reject_unreadable_corner_before_creation(self):
        with self.assertRaisesRegex(ValueError,'хорд'):
            polygon(n=64,Rm=220.,s=.004,Rv=.005)

    def test_limits_and_modes(self):
        for changes in (dict(n=True),dict(n=3),dict(n=5),dict(n=66),dict(n=4.2),
                        dict(Rm=10.),dict(Rv=0.),dict(P=46.),dict(P=-46.),dict(L=52.),
                        dict(C1=90.),dict(H=201.,C1=45.,C2=0.)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                polygon(**changes)
        for basis in ('outer','invalid'):
            with self.assertRaises(ValueError):
                apothem(6,100.,basis)
        for alpha in ((0.,0.),(-15.,8.),(20.,-20.)):
            p = polygon(C1=alpha[0],C2=alpha[1])
            self.assertAlmostEqual(p.height_at(-100.),300.)
            self.assertGreater(p.cut_depth,p.B/2)
