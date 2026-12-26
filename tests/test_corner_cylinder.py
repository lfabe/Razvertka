"""Independent checks for both internal planes of a spatial tee member."""
from dataclasses import replace
from math import cos, pi, sin, sqrt
from types import SimpleNamespace
from unittest import TestCase
from uuid import uuid4

from razvertka import commands, workflow
from razvertka.catalog import application_catalog
from razvertka.composite.records import Child, dump, load
from razvertka.elements.tee_02.geometry import Corner
from razvertka.elements.tee_02.leg import CornerCylinder
from razvertka.elements.tee_02.reader import read_sections
from razvertka.kompas_v24 import storage
from razvertka.record import Record, encode


INPUT = dict(basis='outer', D=200., s=2., H=230., L=6., B=24.)


def edges(points):
    return list(zip(points, points[1:]+points[:1]))


class CornerTests(TestCase):
    def test_both_profiles_have_their_own_height_and_crest(self):
        p = CornerCylinder().prepare(INPUT).geometry
        self.assertEqual((p.margin,p.stock),(107.,337.))
        self.assertAlmostEqual(p.blank_length,628.7686950495524)
        for u in range(360):
            x,y = 99*cos(u*pi/180),99*sin(u*pi/180)
            self.assertAlmostEqual(p.height_at(x,y),min(230.+x,230.-y))
        for inner in (True,False):
            r = 100.-2*inner
            peaks = p.crests(inner)
            self.assertEqual(len(peaks),2)
            for (station,h),a in zip(peaks,(135.,315.)):
                self.assertAlmostEqual(station,99.*(a-24.)*pi/180)
                self.assertAlmostEqual(h,230.+(-r if a==135. else r)/sqrt(2))
        self.assertEqual(p,CornerCylinder().prepare(dict(INPUT,basis='inner',D=196.)).geometry)
        self.assertAlmostEqual(p.low,130.)

    def test_crosses_lip_and_tangent_transition(self):
        for b,sign in ((133.,-1.),(313.,1.)):
            p = Corner(200.,230.,2.,6.,b)
            for inner in (True,False):
                points = p.crests(inner)
                self.assertEqual(len(points),3)
                station,h = points[-1]
                self.assertAlmostEqual(station,p.blank_length-101.*(.06-pi/90))
                self.assertAlmostEqual(h,230.+sign*(102.-2.*inner)/sqrt(2))
        p = Corner(200.,230.,2.,6.,143.)
        for inner in (True,False):
            points = p.crests(inner)
            self.assertEqual(len(points),2)
            self.assertTrue(230.-(102.-2.*inner)/sqrt(2)<points[-1][1]<230.-(100.-2.*inner)/sqrt(2))

    def test_rejects_intersection_at_lip_and_bad_stock(self):
        for changes in (dict(H=100.),dict(H=101.,B=89.),dict(H=101.,B=180.),
                        dict(B=360.),dict(B=True),dict(B=-1.),dict(L=0.),dict(H=float('inf'))):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                CornerCylinder().prepare(dict(INPUT,**changes))
        CornerCylinder().prepare(dict(INPUT,H=101.,B=0.))
        with self.assertRaises(ValueError):
            Corner(200.,230.,2.,6.,0.,-5.)

    def test_caps_and_margin_measured_after_a_manual_change(self):
        p = Corner(200.,230.,2.,6.,74.,3.)
        a,b = p.contour(False),p.contour(True)
        self.assertEqual(a[:2],[(-112.,0.,222.),(112.,0.,-2.)])
        self.assertEqual(b[:2],[(0.,-112.,-2.),(0.,112.,222.)])
        first = [(y,x) for x,y in edges(a)[::-1]]
        second = edges(b)
        h,shift = read_sections(first,second,347.,100.,2.)
        self.assertAlmostEqual(h,237.)
        self.assertAlmostEqual(shift,3.)
        for bad in ([(x,y,z+.02) for x,y,z in b],[(x,y,z+.00002*y) for x,y,z in b],
                    [(x,-y,z) for x,y,z in b],[(x+.01,y,z) for x,y,z in b],a):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                read_sections(first,edges(bad),347.,100.,2.)

    def test_only_accessible_as_a_linked_part(self):
        catalog = application_catalog()
        leg = catalog.get('tee.02.leg')
        self.assertIsInstance(leg,CornerCylinder)
        self.assertNotIn(leg,catalog.list_ready())
        session = SimpleNamespace(document=None,assert_current=lambda:None)
        answer = commands._command(session,'create',lambda *_:(leg.key,INPUT,False))
        self.assertEqual(answer.code,'INVALID_INPUT')
        with self.assertRaises(ValueError):
            workflow.create(session,leg.key,INPUT,False)
        data = leg.prepare(INPUT)
        r = Record(str(uuid4()),data.input,data.seam,data.sheet,{k:k for k in leg.role_types},element=leg.key)
        c = Child(2,str(uuid4()),'tee.a3d','leg1',1,r)
        self.assertEqual(load(dump(c)),c)
        with self.assertRaises(storage.StorageError):
            storage._current(None,encode(r))
        with self.assertRaises(storage.StorageError):
            storage.write_record(SimpleNamespace(ReadOnly=False),r)
        with self.assertRaises(ValueError):
            leg.unpack(replace(r,input=dict(r.input,A1=45.)))
