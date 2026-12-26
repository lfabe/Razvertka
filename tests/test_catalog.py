import unittest
from dataclasses import replace

from razvertka.elements.cone_02.adapter import Cone
from razvertka.catalog import Catalog, application_catalog, trial_catalog
from razvertka.record import RecordError, decode, encode
from tests.test_record import sample
from tests.catalog_cases import READY


class CatalogTests(unittest.TestCase):
    def test_duplicate_key(self):
        catalog = Catalog()
        cone = Cone()
        catalog.register(cone)
        with self.assertRaises(ValueError):
            catalog.register(Cone())
        self.assertIs(catalog.get(cone.key), cone)
        self.assertEqual(catalog.list_ready(), (cone,))

    def test_only_implemented_elements(self):
        catalog = trial_catalog()
        self.assertEqual(tuple(e.key for e in catalog.list_ready()), READY)
        with self.assertRaises(KeyError):
            catalog.get("test.stub")
        with self.assertRaises(ValueError):
            catalog.register(object())

    def test_accepted_composites_in_release(self):
        catalog = application_catalog()
        self.assertEqual(tuple(e.key for e in catalog.list_ready()), READY)
        for key in ('transition.02', 'elbow.01', 'elbow.02', 'elbow.03', 'tee.01', 'tee.02', 'tee.03', 'tee.04', 'tee.05', 'elbow.04'):
            self.assertEqual(catalog.kind(key), 'composite')
            self.assertTrue(catalog.get(key).form().composite)
        self.assertIs(trial_catalog, application_catalog)

    def test_record_checks_registered_version(self):
        record = sample()
        for key in ('transition.02', 'elbow.01', 'elbow.02', 'elbow.03', 'tee.01', 'tee.02', 'tee.03', 'tee.04', 'tee.05', 'elbow.04'):
            with self.assertRaises(RecordError):
                encode(replace(record, element=key))
        with self.assertRaises(RecordError):
            decode(encode(record), catalog=Catalog())
        with self.assertRaises(RecordError):
            encode(replace(record, algorithm=3))

    def test_cone_inputs_are_values(self):
        data = dict(basis="inner", D="200", d=80, H=80, s="2,4", L=6)
        prepared = Cone().prepare(data)
        self.assertEqual(prepared.geometry.bottom, 206)
        self.assertEqual(prepared.input["D"], 200)
        self.assertEqual(prepared.seam["width"], 6)
        for wrong in (dict(data, D=True), dict(data, d=object()), dict(data, extra=2)):
            with self.assertRaises(ValueError):
                Cone().prepare(wrong)
