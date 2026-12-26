"""Offline checks for the 273 release. Reject partial or stale MSI reports."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.polygon_elbow_delivery import verify_delivery
from tests.polygon_elbow_cases import nominal


class PolygonElbowDelivery(TestCase):
    def test_complete_installed_trial(self):
        state = dict(documents=0, input=True, libraries='1'*64)
        data = dict(version='0.18.0', before=state, after=state.copy(),
                    msi='a'*64, zip='b'*64, installed=5, self_test=[0,0], removed=True)
        for n, (stage, origin, local) in enumerate((
                ('created','root',[1]*4), ('seam','sector02',[1,1,2,1]), ('root','root',[2,2,3,2])), 1):
            data[stage] = dict(code='CREATED' if n==1 else 'UPDATED', active=origin, local=local,
                               revision=n, paths=5, actual=nominal(C=80. if n==3 else 90., P3=17. if n>1 else 0.,
                                   R0=120. if n==3 else 100.,n=8 if n==3 else 6),
                               instances=['kit','a','b','c','d'], occurrences=['a','b','c','d'],
                               flat={r:[2.,791.999549 if n==3 else 686.521970] for r in ('inlet','sector01','sector02','outlet')
                                     if origin in ('root',r)},contacts=[6.]*4,errors=[1.e-9]*3,
                               warnings=[] if n==1 else [f'Стык {i}, выступ {side} мм по Z'
                                 for i in (2,3) for side in ('снаружи','изнутри') for _ in range(2)],
                               operations={role:{'sketch':str(i)} for i,role in enumerate(
                                   ('inlet','sector01','sector02','outlet'))},
                               hashes={role:str(i)*64 for i, role in enumerate(
                                   ('root','inlet','sector01','sector02','outlet'))})
        data['installed_rtw'] = {k:data.pop(k) for k in ('created','seam','root')}
        verify_delivery(data)
        for key, value in [('version','0.12.0'), ('removed',False), ('before.documents',1),
                           ('self_test',[0,1]), ('installed',4), ('seam.paths',4), ('root.actual.P3',0.),
                           ('seam.occurrences',['a','c','b','d']), ('root.instances',['kit','b','a','c','d']),
                           ('root.operations.sector01',{}), ('root.flat',{}), ('root.actual.C',90.),
                           ('root.actual.R0',300.),('root.actual.R',120.),('root.actual.n',6),
                           ('seam.flat.sector02',[2.,775.]),('root.warnings',[]),('seam.errors',[0.]*2)]:
            bad = deepcopy(data)
            obj = bad['installed_rtw'] if key.startswith(('seam.','root.')) else bad
            *prefix, field = key.split('.')
            for item in prefix:
                obj = obj[item]
            obj[field] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_delivery(bad)
