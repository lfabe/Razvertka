import unittest
from dataclasses import replace

from razvertka.elements.cone_02.adapter import Cone
from razvertka.catalog import Catalog, application_catalog, trial_catalog
from razvertka.record import RecordError, decode, encode
from tests.test_record import sample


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
        self.assertEqual([e.key for e in catalog.list_ready()],
                         ["cone.02", "cylinder.01", "cylinder.02", "cylinder.03", "cylinder.04", "cylinder.05", "cone.01", "cone.03", "cone.04", "cone.05", "cone.06", "transition.02"])
        with self.assertRaises(KeyError):
            catalog.get("test.stub")
        with self.assertRaises(ValueError):
            catalog.register(object())

    def test_duck_in_release(self):
        catalog = application_catalog()
        self.assertEqual(len(catalog.list_ready()), 12)
        self.assertEqual(catalog.list_ready()[-1].key, 'transition.02')
        self.assertEqual(catalog.kind('transition.02'), 'composite')
        self.assertIs(trial_catalog, application_catalog)

    def test_record_checks_registered_version(self):
        record = sample()
        with self.assertRaises(RecordError):
            encode(replace(record, element='transition.02'))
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
