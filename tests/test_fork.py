"""Independent checks of the dimensions, common bevel and rotated coordinates."""
from math import atan, cos, degrees, dist, hypot, radians, sin, tan
from types import SimpleNamespace
from unittest import TestCase

from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.model import KitError
from razvertka.elements.tee_04.adapter import Tee4, Leg
from .fork_cases import symmetric,turned


def dimensions(member):
    return SimpleNamespace(**member.inputs, changes={}, unfolded=False, complete=True, shift=0.,
                           stock=section(member).stock)


def section(member):
    return Leg().prepare(dict(member.inputs)).geometry


class ForkGeometry(TestCase):
    def test_reference_from_nominal_diameters_and_quartic(self):
        for data,expected in ((symmetric(),(9.934645,300.120872,157.361878,230.265187,200.,346.410162)),
                              (turned(),(9.251211,320.078556,175.370646,226.363391,246.637868,352.235379))):
            layout = Tee4().prepare(data)
            self.assertEqual([m.role for m in layout.members],['left','right'])
            self.assertEqual(len(layout.joints),1)
            for sign,m in zip((-1,1),layout.members):
                self.assertEqual('tee.04.leg',m.key)
                p = section(m)
                beta = atan(p.k)
                t,l,s = tan(beta/2),data['Lp'],data['s']
                delta = data['D']-data['d']
                self.assertAlmostEqual(delta*(t**4-1)+4*l*t*(t*t+1)-8*s*t*t,0.,places=9)
                self.assertAlmostEqual(degrees(beta),expected[0],places=5)
                self.assertAlmostEqual(p.bottom,expected[1],places=5)
                self.assertAlmostEqual(2*p.radius(p.datum+s*sin(beta)),data['D'])
                self.assertAlmostEqual(2*p.radius(p.datum+l),data['d'])
                self.assertLess(dist(m.pose.point((0.,0.,p.datum+l)),(sign*expected[4],0.,expected[5])),1e-6)
                for phi,pt in ((0.,(0.,0.,expected[3])),(180.,(sign*expected[2],0.,0.)),
                               (90.,(0.,-sign*p.bottom/2,0.)),(270.,(0.,sign*p.bottom/2,0.))):
                    az = radians(phi-p.seam)
                    z = p.rim(False,az)
                    local = p.radius(z)*cos(az),p.radius(z)*sin(az),z
                    self.assertLess(dist(m.pose.point(local),pt),1e-6)
                self.assertEqual((len(p.contour(False)),len(p.contour(True))),(5,4))

    def test_equivalent_inner_input_and_inversion(self):
        for v in (symmetric(),turned(),dict(symmetric(),Ar=45.,B1=205.)):
            kit = Tee4()
            normal = kit.prepare(v)
            p = section(normal.members[0])
            inner = dict(v,basis="inner",D=v['D']-2*p.step,d=v['d']-2*p.step)
            layout = kit.prepare(inner)
            measured = {m.role:dimensions(m) for m in layout.members}
            for x,y in zip(normal.members,layout.members):
                self.assertLess(dist(x.pose.origin,y.pose.origin),1e-10)
                self.assertAlmostEqual(section(x).bottom,section(y).bottom)
                self.assertAlmostEqual(section(x).top,section(y).top)
            for inputs in (v,inner):
                result = kit.recover(measured,inputs['basis'])
                self.assertEqual(set(result),set(inputs))
                for k in kit.fields:
                    self.assertAlmostEqual(result[k],inputs[k])
            measured['right'].H += 10.
            with self.assertRaises(DimensionConflict):
                kit.recover(measured,'outer')

    def test_dimension_and_seam_limits(self):
        for change in (dict(D=150.),dict(Ar=0.),dict(Ar=90.),dict(Ar=1.),dict(B1=0.),
                       dict(B2=100.),dict(B1=269.),dict(B2=360.),dict(L=64.),
                       dict(Lp=90.),dict(s=0.),dict(d=float("inf")),dict(L=-1.)):
            with self.subTest(change=change),self.assertRaises(KitError):
                Tee4().prepare(dict(symmetric(),**change))
        kit = Tee4()
        self.assertEqual(section(kit.prepare(dict(symmetric(),L=20.)).members[0]).lap,20.)
        self.assertEqual(kit.editable_fields('left'),('B1',))
        self.assertEqual(kit.editable_fields('right'),('B2',))
        with self.assertRaises(KitError):
            kit.editable_fields('run')

    def test_lap_has_two_bounded_ends_and_constant_arc_length(self):
        from math import atan2
        for m in Tee4().prepare(turned()).members:
            p = section(m)
            for i in range(21):
                lo,hi = (p.boundary(end,i/20) for end in (False,True))
                for point in (lo,hi,p.contact(i/20,(lo[-1]+hi[-1])/2)):
                    x,y,z = point
                    self.assertAlmostEqual(p.radius(z),hypot(x,y))
                    self.assertAlmostEqual(p.radius(z)*atan2(y,x),p.lap*i/20)
                self.assertAlmostEqual(m.pose.point(lo)[2],0.)
                self.assertAlmostEqual(hi[-1],p.datum+p.height)
                self.assertGreater(hi[-1],lo[-1])
            self.assertEqual(len(p.crest_angles()),2)
            for theta in p.crest_angles():
                self.assertAlmostEqual(p.rim(False,theta),p.datum)
                self.assertLess(p.deviation(False,p.flat(False,theta)),1e-8)
