"""Persisted links, folded geometry, creases and both developing operations."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.fork_delivery import verify_delivery
from razvertka.elements.tee_04.adapter import Leg
from .fork_cases import symmetric,turned


class ForkDelivery(TestCase):
    def test_reject_wrong_diameters_ends_links_or_unconfirmed_sheet(self):
        state = dict(documents=0,input=True,libraries='1'*64)
        report = dict(version='0.24.0',before=state,after=state.copy(),msi='a'*64,zip='b'*64,
                      installed=5,self_test=[0,0],removed=True,installed_rtw={})
        for n,(key,origin,local,v) in enumerate((
                ('created','root',[1,1],symmetric()),('seam','left',[2,1],dict(symmetric(),B1=205.)),
                ('root','root',[3,2],turned())),1):
            x,z,base,peak = ((246.637868,352.235379,320.078556,226.363391) if n==3 else
                             (200.,346.410162,300.120872,230.265187))
            roles = ('left','right')
            report['installed_rtw'][key] = dict(
                code='CREATED' if n==1 else 'UPDATED',active=origin,revision=n,paths=3,actual=v,
                instances=['kit','a','b'],occurrences=['a','b'],local=local,
                flat={r:dict(thickness=v['s'],error=.07966,creases=[0.,1e-8])
                      for r in roles if origin in ('root',r)},
                ends=dict(left=[-x,0.,z],right=[x,0.,z]),bases=dict.fromkeys(roles,base),
                apex=dict.fromkeys(roles,peak),contacts=[v['L']]*2,errors=[2e-5,1e-6],warnings=[],
                operations={r:{k:k for k in Leg.role_types} for r in roles},
                hashes={r:str(i)*64 for i,r in enumerate(('root',*roles))})
        verify_delivery(report)
        for path,value in (('seam.actual.B2',20.),('root.local',[2,2]),('root.actual.Ar',70.),
                           ('created.bases.left',300.),('root.apex.right',160.),
                           ('root.ends.left',[246.637868,0.,352.235379]),('root.flat.right.creases',[.002,0.]),
                           ('root.flat.left.error',float('nan')),('seam.flat',{}),('root.paths',4),
                           ('root.errors',[0.]),('root.errors',[.0,.012]),('seam.operations.left',{})):
            data = deepcopy(report)
            node = data['installed_rtw']
            *keys,last = path.split('.')
            for k in keys:
                node = node[k]
            node[last] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                verify_delivery(data)
