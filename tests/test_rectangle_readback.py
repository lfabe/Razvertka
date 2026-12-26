"""The stored values are not a source of measured profile or cut dimensions."""
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase

from razvertka.elements.shaped_rect.geometry import Rectangle
from razvertka.elements.shaped_rect.reader import read_section
from razvertka.elements.section import match_profile


def contour(p, upper):
    corners = p.contour(upper)
    return list(zip(corners,corners[1:]+corners[:1]))


def flip(p):
    return replace(p, start=p.end, end=p.start, sweep=-p.sweep)


class ProfileReadback(TestCase):
    def setUp(self):
        self.p = Rectangle(A=200.,B=160.,H=300.,Rv=8.,s=2.,L=6.,P=0.,C1=15.,C2=10.)

    def read(self,p,**changes):
        args = dict(edges=p.profile(), bottom=contour(p,False), top=contour(p,True),
                    thickness=p.s, stock=p.stock)
        return read_section(**dict(args, **changes))

    def test_reverse_and_permute(self):
        for vals in ({},dict(C1=0.,C2=0.,P=-17.,L=25.,Rv=10.,s=1.5),
                     dict(C1=-12.,C2=22.,A=250.,B=255.,P=18.,shift=3.5),
                     dict(C1=-30.,C2=-5.,Rv=4.,P=50.,shift=-2.)):
            p = replace(self.p,**vals)
            edges = [flip(el) for el in reversed(p.profile())]
            bottom = [(b,a) for a,b in reversed(contour(p,False))]
            top = contour(p,True)
            actual = self.read(p,edges=edges,bottom=bottom,top=top[1:]+top[:1])
            for k in p.__dataclass_fields__:
                self.assertAlmostEqual(getattr(p,k),getattr(actual,k))
            order = match_profile(p.profile(),edges)
            self.assertEqual(order,[(i,True) for i in reversed(range(12))])

    def test_independent_size_and_angle_change(self):
        p = self.p
        # A user moved the lower cutting edge by 2 mm without changing stock.
        old = contour(p,False)
        points = [a for a,b in old]
        points[:2] = [(x,y,z+2.) for x,y,z in points[:2]]
        actual = self.read(p,bottom=list(zip(points,points[1:]+points[:1])))
        self.assertAlmostEqual(actual.H,298.)
        self.assertAlmostEqual(actual.shift,2.)
        self.assertAlmostEqual(actual.C2,p.C2)
        actual = self.read(p,edges=replace(p,L=12.,P=7.).profile())
        self.assertAlmostEqual(actual.L,12.)
        self.assertAlmostEqual(actual.P,7.)

    def test_ambiguous_or_missing(self):
        p = self.p
        pieces = list(p.profile())
        wrong = pieces.copy()
        wrong[1] = replace(wrong[1],center=(1.,1.))
        for changes in (dict(edges=pieces[:-1]),dict(edges=pieces+[pieces[0]]),dict(edges=wrong),
                        dict(top=contour(p,False)),dict(bottom=contour(p,False)[:-1]),
                        dict(thickness=1.),dict(stock=200.),dict(stock=float('nan'))):
            with self.subTest(change=changes.keys()), self.assertRaises(ValueError):
                self.read(p,**changes)
        with self.assertRaises(ValueError):
            match_profile(pieces, [pieces[1],*pieces[1:]])

    def test_rejects_corrupt_arc_even_if_ends_match(self):
        for changes in (dict(sweep=float('nan')), dict(center=(float('nan'),70.))):
            pieces = list(self.p.profile())
            pieces[1] = replace(pieces[1], **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.read(self.p, edges=pieces)

    def test_reads_actual_model_and_flags_changed_values(self):
        from unittest.mock import patch
        from razvertka.elements.shaped_rect.reader import measure
        p = replace(self.p,A=215.,L=9.,C2=0.,P=-8.)
        snap = NS(unfolded=True)
        rec = NS(input=dict(A=196.,B=156.,s=2.,H=300.,Rv=8.,C1=15.,C2=10.,P=0.,basis='inner'),
                 seam=dict(width=6.))
        with patch('razvertka.kompas_v24.section.read_model',return_value=p):
            m = measure(snap,rec)
        self.assertTrue(m.complete and m.unfolded)
        self.assertEqual((m.A,m.B,m.Rv),(211.,156.,8.))
        self.assertEqual(m.changes,dict(A=(196.,211.),L=(6.,9.),C2=(10.,0.),P=(0.,-8.)))
        with patch('razvertka.kompas_v24.section.read_model',side_effect=ValueError('Дуги')):
            m = measure(snap,rec)
        self.assertFalse(m.complete)
        self.assertIsNone(m.A)
        self.assertIn('Дуги',m.errors['model'])

    def test_steep_manual_tilt_is_limited_in_mm_at_the_lip(self):
        from unittest.mock import patch
        from razvertka.elements.shaped_rect.reader import measure
        from razvertka.elements.shaped_rect.adapter import RectangularPipe
        from tests.test_rectangular import nominal
        element = RectangularPipe()
        for key in ('C1','C2'):
            raw = nominal(H=1500.,C1=0.,C2=0.)
            raw[key] = 80.
            params = element.prepare(raw)
            record = NS(input=params.input,seam=params.seam)
            before = NS(**raw,shift=0.)
            for delta, changed in ((.0009,True),(.000001,False)):
                p = replace(params.geometry,**{key:80.+delta})
                with patch('razvertka.kompas_v24.section.read_model',return_value=p):
                    result = measure(NS(unfolded=False),record)
                with self.subTest(key=key,delta=delta):
                    self.assertTrue(result.complete)
                    self.assertEqual(key in result.changes,changed)
                    self.assertEqual(element.same(before,result),not changed)
                    self.assertEqual(element.matches(result,params),not changed)
