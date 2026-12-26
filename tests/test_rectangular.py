from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.elements.shaped_rect.adapter import RectangularPipe
from razvertka.record import Record, RecordError, decode, encode


def nominal(**changes):
    return dict(dict(A=200.,B=160.,H=300.,Rv=8.,s=2.,L=6.,P=0.,C1=15.,C2=10.,basis='outer'),**changes)


class RectangularAdapter(unittest.TestCase):
    def setUp(self):
        self.pipe = RectangularPipe()
        self.catalog = application_catalog()
        if self.pipe.key not in [e.key for e in self.catalog.list_ready()]:
            self.catalog.register(self.pipe)
        self.roles = dict(profile=5,shell=545,baseSketch=5,baseCut=26,topSketch=5,topCut=26)

    def test_normalize_and_save(self):
        e = self.pipe
        a = e.prepare(nominal(A='196,0',B='156',basis='inner'))
        self.assertEqual(e.key,'shaped.rect')
        self.assertEqual(e.role_types,self.roles)
        self.assertEqual(a.input,dict((k,v) for k,v in nominal(A=196.,B=156.,basis='inner').items() if k!='L'))
        self.assertEqual(a.geometry,e.prepare(nominal()).geometry)
        self.assertEqual(a.seam,{'mode':'lap','width':6.})
        features = {k:str(uuid4()) for k in self.roles}
        rec = Record(str(uuid4()),a.input,a.seam,a.sheet,features,element=e.key)
        raw = encode(rec,catalog=self.catalog)
        self.assertEqual(decode(raw,catalog=self.catalog),rec)
        self.assertEqual(e.unpack(rec),a)
        for change in (dict(input=dict(a.input,H='300')),dict(sheet={'kFactor':.32}),
                       dict(features=dict(features,tip='tip')),dict(seam={'mode':'gap','width':2.})):
            with self.assertRaises(RecordError):
                encode(replace(rec,**change),catalog=self.catalog)

    def test_invalid_input(self):
        for values in (nominal(A=True),nominal(basis='bad'),nominal(P=''),
                       nominal(C2='inf'),nominal(extra=0),nominal(A=0),nominal(Rv=0)):
            with self.assertRaises(ValueError):
                self.pipe.prepare(values)

    def test_matching_measurement_and_feature_references(self):
        e = self.pipe
        a = NS(**nominal(),shift=0.)
        self.assertTrue(e.matches(a,e.prepare(nominal())))
        self.assertFalse(e.matches(a,e.prepare(nominal(P=12.))))
        self.assertTrue(e.same(a,NS(**nominal(),shift=.0001)))
        self.assertFalse(e.same(a,NS(**nominal(),shift=.005)))
        self.assertFalse(e.same(a,NS(**nominal(B=180.),shift=0.)))
        roles = {k:NS(Reference=i) for i,k in enumerate(e.role_types,1)}
        before = NS(roles=tuple(sorted((k,v.Reference) for k,v in roles.items())))
        e.verify(NS(before=before),roles,e.prepare(nominal()))
        roles['profile'].Reference=100
        with self.assertRaises(ValueError):
            e.verify(NS(before=before),roles,e.prepare(nominal()))
