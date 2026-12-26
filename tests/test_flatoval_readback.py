from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.elements.shaped_flatoval.adapter import FlatOvalPipe
from razvertka.elements.shaped_flatoval.reader import read_section, measure
from razvertka.record import Record, encode, decode, RecordError
from tests.test_flatoval_geometry import oval
from tests.test_rectangle_readback import flip, contour


def nominal(**changes):
    return dict(dict(A=160.,B=260.,H=300.,s=2.,L=6.,P=0.,C1=15.,C2=10.,basis='outer'), **changes)


class FlatOvalReadback(TestCase):
    def read(self,p,**changes):
        values = dict(edges=p.profile(),bottom=contour(p,False),top=contour(p,True),
                      thickness=p.s,stock=p.stock)
        return read_section(**dict(values,**changes))

    def test_reorder_reverse_and_signed_trims(self):
        for v in ({},dict(C1=-12.,C2=22.,A=120.,B=175.,shift=2.,P=-11.,L=13.),
                  dict(C1=0.,C2=0.,s=1.5,P=42.,L=7.)):
            p = oval(**v)
            actual = self.read(p, edges=[flip(s) for s in reversed(p.profile())])
            for k in p.__dataclass_fields__:
                self.assertAlmostEqual(getattr(p,k),getattr(actual,k))

    def test_rejects_alternate_arc_with_identical_ends_and_shifted_tangent(self):
        p = oval()
        for i in (1,3):
            for change in (dict(sweep=-p.profile()[i].sweep),dict(center=(0.,0.)),
                           dict(end=(80.,0.))):
                edges = list(p.profile())
                edges[i] = replace(edges[i],**change)
                with self.assertRaises(ValueError):
                    self.read(p,edges=edges)
        for change in (dict(thickness=2.1),dict(edges=p.profile()[:-1]),dict(stock=240.)):
            with self.assertRaises(ValueError):
                self.read(p,**change)

    def test_fractional_mm_excludes_both_margins_in_either_basis(self):
        for basis,delta in [('outer',0.),('inner',4.)]:
            sizes = nominal(A=160.-delta,B=260.1-delta,basis=basis)
            for sign in (-1.,1.):
                with self.subTest(basis=basis,sign=sign),self.assertRaises(ValueError):
                    FlatOvalPipe().prepare(dict(sizes,P=sign*44.049))
                FlatOvalPipe().prepare(dict(sizes,P=sign*44.0489999))

    def test_record_actual_sizes_and_inner_dimensions(self):
        element = FlatOvalPipe()
        catalog = application_catalog()
        if element.key not in [e.key for e in catalog.list_ready()]:
            catalog.register(element)
        for basis,delta in [('outer',0),('inner',4)]:
            data = nominal(basis=basis,A=160.-delta,B=260.-delta)
            prepared = element.prepare(data)
            self.assertEqual(prepared.geometry,oval())
            features = {k: str(uuid4()) for k in element.role_types}
            rec = Record(str(uuid4()),prepared.input,prepared.seam,prepared.sheet,
                         features,element=element.key)
            self.assertEqual(decode(encode(rec,catalog=catalog),catalog=catalog),rec)
            with self.assertRaises(RecordError):
                encode(replace(rec,input=dict(rec.input,B=120.)),catalog=catalog)
            with patch('razvertka.kompas_v24.section.read_model',return_value=oval()):
                before = measure(NS(unfolded=False),rec)
            self.assertTrue(element.matches(before,prepared))
            with patch('razvertka.kompas_v24.section.read_model',return_value=oval(A=170.,B=265.,P=15.)):
                changed = measure(NS(unfolded=True),rec)
            self.assertTrue(changed.unfolded and changed.complete)
            self.assertEqual((changed.A,changed.B),(170.-delta,265.-delta))
            self.assertEqual(set(changed.changes),{'A','B','P'})
            self.assertFalse(element.same(changed,before))
            self.assertFalse(element.matches(changed,prepared))
