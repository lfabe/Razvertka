from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.elements.shaped_polygon.adapter import PolygonPipe
from razvertka.elements.shaped_polygon.reader import measure, read_section
from razvertka.record import Record, encode, decode, RecordError
from tests.test_polygon_geometry import polygon
from tests.test_rectangle_readback import contour, flip


def nominal(**changes):
    return dict(dict(R=100., n=6, H=300., Rv=8., s=2., L=6., P=0., C1=15., C2=10.,
                     basis='inscribed'),**changes)


class PolygonReadback(unittest.TestCase):
    def read(self, p, **args):
        data = dict(edges=[flip(el) for el in reversed(p.profile())],
                    thickness=p.s, bottom=contour(p,False), top=contour(p,True), stock=p.stock)
        return read_section(**dict(data,**args))

    def test_reverse_reorder_and_both_axes(self):
        for n in (4,6,8,10,14,30,64):
            p = polygon(n=n,Rm=210.,s=1.5,L=7.,P=1.,C1=-10.,C2=12.,shift=2.)
            actual = self.read(p)
            for k in p.__dataclass_fields__:
                self.assertAlmostEqual(getattr(actual,k),getattr(p,k))

    def test_detects_non_regular_sketch_and_lost_corner(self):
        p = polygon()
        edges = list(p.profile())
        for updates in (dict(edges=edges[:-1]), dict(edges=edges[:-4]),
                        dict(edges=edges+[edges[-1],edges[0]]),
                        dict(edges=[*edges[:3], replace(edges[3],center=(2.,3.)), *edges[4:]]),
                        dict(edges=[*edges[:5], replace(edges[5],sweep=.2), *edges[6:]]),
                        dict(thickness=2.1),dict(stock=240.)):
            with self.assertRaises(ValueError):
                self.read(p, **updates)

    def test_radius_mode_roundtrip_and_actual_profile(self):
        e = PolygonPipe()
        catalog = application_catalog()
        if e.key not in [a.key for a in catalog.list_ready()]:
            catalog.register(e)
        for basis, radius in [('inscribed',100.),('circumscribed',115.47005383792515)]:
            prepared = e.prepare(nominal(basis=basis, R=radius, n='6'))
            self.assertAlmostEqual(prepared.geometry.Rm,100.)
            self.assertIs(type(prepared.input['n']),int)
            features = {k:str(uuid4()) for k in e.role_types}
            rec = Record(str(uuid4()),prepared.input,prepared.seam,prepared.sheet,features,element=e.key)
            self.assertEqual(decode(encode(rec,catalog=catalog),catalog=catalog),rec)
            with self.assertRaises(RecordError):
                encode(replace(rec,input=dict(rec.input,n=5)),catalog=catalog)
            with patch('razvertka.kompas_v24.section.read_model',return_value=polygon()):
                same = measure(NS(unfolded=False),rec)
            self.assertTrue(e.matches(same,prepared))
            self.assertFalse(same.changes)
            with patch('razvertka.kompas_v24.section.read_model',return_value=polygon(n=8,Rm=110.,P=3.)):
                actual = measure(NS(unfolded=True),rec)
            self.assertEqual(actual.n,8)
            self.assertTrue(actual.unfolded and actual.complete)
            self.assertAlmostEqual(actual.R,110. if basis=='inscribed' else 119.063142032)
            self.assertEqual(set(actual.changes),{'R','n','P'})
            self.assertFalse(e.same(actual,same))

    def test_invalid_radius_or_face_count(self):
        for field,value in [('R',0.),('R','nan'),('basis','inner'),('n',False),('n','6,3'),('n',9)]:
            with self.assertRaises(ValueError):
                PolygonPipe().prepare(nominal(**{field:value}))
