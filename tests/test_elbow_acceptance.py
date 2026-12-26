from copy import deepcopy
from unittest import TestCase

from probes.v24.elbow_trial import verify_row
from tests.elbow_cases import nominal


class ElbowAcceptance(TestCase):
    def test_reject_incomplete_evidence(self):
        row = dict(code='CREATED', active='root', local=[1]*4, revision=1, actual=nominal(),
                   instances=['kit','a','b','c','d'], occurrences=['a','b','c','d'],
                   cycles=[[2.,2.] for _ in range(4)], contacts=[6.]*4, errors=[1.e-9]*3,
                   hashes={role:str(i)*64 for i, role in enumerate(
                       ('root','inlet','sector01','sector02','outlet'))})
        verify_row(row, nominal(), 1, 'root', [1]*4)
        for k, value in [('active','outlet'), ('revision',2), ('local',[1,1,2,1]),
                         ('actual',nominal(B4=45.)), ('contacts',[6.,6.,6.,5.]), ('hashes',{}),
                         ('instances',['kit','a','b','b','d']), ('occurrences',['a','b','c']),
                         ('errors',[0.]*2), ('errors',[0.,.002,0.]), ('cycles',[[2.]*2]*3),
                         ('cycles',[[2.]*2]*3+[[2.,1.9]]), ('code','UNCHANGED')]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                verify_row(dict(deepcopy(row), **{k:value}), nominal(), 1, 'root', [1]*4)
