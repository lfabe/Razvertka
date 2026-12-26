"""Make sure a failed native check cannot pass from the record alone."""
from copy import deepcopy
import unittest
from uuid import uuid4

from probes.v24.rectangle_trial import CASES, RectangularPipe
from probes.v24.section_trial import verify_rows


class RectangleEvidence(unittest.TestCase):
    def test_reject_incomplete_or_stale_measurements(self):
        e = RectangularPipe()
        features = {k:str(uuid4()) for k in e.role_types}
        instance = str(uuid4())
        rows = [dict(revision=i, key=e.key, flat=flat, actual=values, solid=True,
                     instance=instance, features=features.copy(),
                     length=e.prepare(values).geometry.blank_length, thickness=values['s'])
                for i,(values,flat) in enumerate(CASES,1)]
        verify_rows(rows,e,CASES)
        for field,value in (('instance',str(uuid4())), ('key','cone.06'), ('features',{}), ('actual',{}),
                            ('revision',1), ('flat',not CASES[1][1]),('solid',False),
                            ('length',rows[1]['length']+.002),('thickness',float('nan'))):
            bad = deepcopy(rows)
            bad[1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_rows(bad,e,CASES)
        with self.assertRaises(ValueError):
            verify_rows(rows[:-1],e,CASES)
        rows[0]['actual'] = dict(rows[0]['actual'],C1=rows[0]['actual']['C1']+.0009)
        with self.assertRaises(ValueError):
            verify_rows(rows,e,CASES)
