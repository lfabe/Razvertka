import math
from unittest import TestCase

from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.model import KitError
from razvertka.composite.round_members import span
from razvertka.elements.elbow_03.adapter import PolygonElbow
from razvertka.kompas_v24.assembly import _match_section
from tests.polygon_elbow_cases import measured, nominal
from tests.section_elbow_cases import change


class PolygonElbowGeometry(TestCase):
    def setUp(self):
        self.e = PolygonElbow()

    def test_example_and_two_radius_fields(self):
        for basis,radius in (('inscribed',100.),('circumscribed',115.47005383792515)):
            layout = self.e.prepare(nominal(R0=radius,basis=basis))
            self.assertEqual(layout.key,'elbow.03')
            self.assertEqual(len(layout.members),4)
            self.assertGreaterEqual(span(layout),300.)
            expected = (207.179676972449,214.359353944898,214.359353944898,257.179676972449)
            for i,m in enumerate(layout.members):
                self.assertEqual(m.key,'shaped.polygon')
                self.assertEqual(m.inputs['R'],radius)
                self.assertNotIn('R0',m.inputs)
                p = self.e.pipe.prepare(dict(m.inputs)).geometry
                self.assertAlmostEqual(p.Rm,100.)
                self.assertAlmostEqual(p.Rb,115.47005383792515)
                self.assertAlmostEqual(p.blank_length,686.521969577345)
                self.assertAlmostEqual(p.H,expected[i])
                self.assertEqual((p.C1,p.C2),(15. if i<3 else 0.,15. if i else 0.))
            self.assertAlmostEqual(layout.members[0].pose.origin[0],300.)

    def test_mitre_surfaces_and_opposing_flats(self):
        for n,m,c in ((4,1,180.),(8,2,90.),(6,99,15.),(10,3,45.),(64,1,70.)):
            layout = self.e.prepare(nominal(m,n=n,R0=180.,C=c,L1=0.,L2=0.))
            for a,b,j in zip(layout.members,layout.members[1:],layout.joints):
                p,q = [self.e.pipe.prepare(dict(k.inputs)).geometry for k in (a,b)]
                for piece in p.profile():
                    for depth in (0.,2.):
                        x,y = piece.point(.5,depth)
                        u,v = a.pose.point((x,y,p.limits(x)[1])),b.pose.point((x,y,q.limits(x)[0]))
                        self.assertLess(math.dist(u,v),1e-8)
                        self.assertAlmostEqual(math.sumprod(u,j.normal),math.sumprod(j.center,j.normal))
        # A square and an octagon can have identical bounding boxes.
        a,b = layout.members[:2]
        with self.assertRaises(KitError):
            _match_section(layout.joints[0],a.pose,b.pose,(100.,100.,8.,2.,4),(100.,100.,8.,2.,8))

    def test_invalid_or_too_short(self):
        for fields in (dict(n=5),dict(n=3),dict(n=66),dict(n=True),dict(n=7.5),dict(R0=0.),
                       dict(R=102.),dict(n=64),dict(P2=46.),dict(P1=-46.),
                       dict(basis='inner'),dict(basis='circumscribed',R=88.)):
            with self.subTest(fields=fields),self.assertRaises(KitError):
                self.e.prepare(dict(nominal(),**fields))

    def test_roundtrip_across_bases_with_displaced_stock(self):
        values = nominal(n=8,R=390.,P1=8.,P3=-13.,L1=0.,C=150.)
        data = measured(self.e.prepare(values))
        external = 100./math.cos(math.pi/8)
        data = change(data,'sector01',basis='circumscribed',R=external,shift=8.)
        for basis,r in (('inscribed',100.),('circumscribed',external)):
            read = self.e.recover(data,basis)
            for k,v in dict(values,basis=basis,R0=r).items():
                if k=='basis':
                    self.assertEqual(read[k],v)
                else:
                    self.assertAlmostEqual(read[k],v)
            old = self.e.prepare(read)
            now = self.e.plan_change(read,data)
            self.assertEqual(now.members[1].pose.origin,old.members[1].pose.point((0.,0.,-8.)))
        for k,v,field in (('R',external+4.,'R0'),('n',6,'n'),('Rv',10.,'Rv'),('H',200.,'R')):
            with self.subTest(k=k),self.assertRaises(DimensionConflict) as err:
                self.e.recover(change(data,'sector01',**{k:v}),'inscribed')
            self.assertIn(field,err.exception.conflicts)
