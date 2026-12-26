import math
from dataclasses import replace
import unittest

from razvertka.elements.shaped_flatoval.geometry import FlatOval


def oval(**values):
    return FlatOval(**dict(dict(A=160.,B=260.,H=300.,s=2.,L=6.,P=0.,C1=15.,C2=10.), **values))


class FlatOvalGeometry(unittest.TestCase):
    def test_dimensions_radii_and_length(self):
        p = oval()
        self.assertEqual(p.Rv,78.)
        self.assertEqual(p.half_straight,50.)
        self.assertEqual(p.range_p,(-44.,44.))
        self.assertAlmostEqual(p.blank_length,702.80665035512)
        self.assertAlmostEqual(p.low,300.-162.*(math.tan(math.pi/12)+math.tan(math.pi/18)))
        self.assertEqual(p.contact(.5),(80.,3.))
        self.assertEqual(p.cut_depth,264.)

    def test_tangent_arcs_and_neutral_perimeter(self):
        for v in ({},dict(A=125.,B=200.,P=-22.,s=1.5),dict(P=43.,C1=-22.,C2=10.),
                  dict(A=20.,B=36.,s=1.,P=1.,L=5.,C1=0.,C2=0.)):
            p = oval(**v)
            pieces = p.profile()
            self.assertEqual(len(pieces),8)
            self.assertEqual(sum(s.arc for s in pieces),4)
            for a,b in zip(pieces,pieces[1:]):
                self.assertLess(math.dist(a.tangent(1.),b.tangent(0.)),1e-10)
                for depth in (0.,p.s/2,p.s):
                    self.assertLess(math.dist(a.point(1.,depth),b.point(0.,depth)),1e-10)
            for arc,sign in [(pieces[1],1.),(pieces[3],-1.)]:
                for depth in (0.,p.s/2,p.s):
                    self.assertAlmostEqual(arc.point(.5,depth)[1],sign*(p.B/2-depth))
                    self.assertAlmostEqual(arc.length(depth),math.pi*(p.A/2-depth))
            self.assertAlmostEqual(p.blank_length,2*(p.B-p.A)+math.pi*(p.A-p.s)
                                   -3*p.s+5*p.s*math.acos(.8)+p.L)
            for i in range(11):
                self.assertLess(math.dist(pieces[-1].point(i/10,p.s),p.contact(i/10)),1e-10)
                self.assertGreater(p.height_at(p.A/2+p.s),0.)

    def test_invalid_and_limit(self):
        p = oval()
        for v in (dict(B=160.),dict(B=120.),dict(A=4.),dict(A=0.),dict(B=172.),
                  dict(L=0.),dict(P=-44.),dict(P=44.),dict(P=-43.9995),dict(P=43.9995),
                  dict(C1=45.,C2=0.,H=161.),dict(C2=90.),dict(A=float('nan'))):
            with self.subTest(v),self.assertRaises(ValueError):
                replace(p,**v)
        for y in (-43.998,43.998):
            self.assertEqual(oval(P=y).P,y)
