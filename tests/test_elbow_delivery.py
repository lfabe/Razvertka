"""Offline checks for the 271 release. Reject partial or stale MSI reports."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.elbow_delivery import verify_delivery
from tests.elbow_cases import nominal


class ElbowDelivery(TestCase):
    def test_complete_installed_trial(self):
        state = dict(documents=0, input=True, libraries='1'*64)
        data = dict(version='0.13.0', before=state, after=state.copy(),
                    msi='a'*64, zip='b'*64, installed=5, self_test=[0,0], removed=True)
        for n, (stage, origin, local) in enumerate((
                ('created','root',[1]*4), ('seam','sector02',[1,1,2,1]), ('root','root',[2,2,3,2])), 1):
            data[stage] = dict(code='CREATED' if n==1 else 'UPDATED', active=origin, local=local,
                               revision=n, paths=5, actual=nominal(A=80. if n==3 else 90., B3=143. if n>1 else 90.),
                               instances=['kit','a','b','c','d'], occurrences=['a','b','c','d'],
                               cycles=[[2.,2.] for _ in range(4)], contacts=[6.]*4, errors=[1.e-9]*3,
                               operations={role:{'sketch':str(i)} for i,role in enumerate(
                                   ('inlet','sector01','sector02','outlet'))},
                               hashes={role:str(i)*64 for i, role in enumerate(
                                   ('root','inlet','sector01','sector02','outlet'))})
        data['installed_rtw'] = {k:data.pop(k) for k in ('created','seam','root')}
        verify_delivery(data)
        for key, value in [('version','0.12.0'), ('removed',False), ('before.documents',1),
                           ('self_test',[0,1]), ('installed',4), ('seam.paths',4), ('root.actual.B3',90.),
                           ('seam.occurrences',['a','c','b','d']), ('root.instances',['kit','b','a','c','d']),
                           ('root.operations.sector01',{}), ('root.cycles',[]), ('root.actual.A',90.)]:
            bad = deepcopy(data)
            obj = bad['installed_rtw'] if key.startswith(('seam.','root.')) else bad
            *prefix, field = key.split('.')
            for item in prefix:
                obj = obj[item]
            obj[field] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_delivery(bad)
