"""Incomplete kit evidence must not pass the installed acceptance check."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.tee_delivery import verify_delivery
from .tee_cases import tee1, changed


class TeeDelivery(TestCase):
    def test_three_joints_and_unchanged_links(self):
        state = dict(documents=0,input=True,libraries='1'*64)
        report = dict(version='0.21.0',before=state,after=state.copy(),msi='a'*64,zip='b'*64,
                      installed=5,self_test=[0,0],removed=True,installed_rtw={})
        roles = ('leg1','leg2','leg3')
        for n,(key,origin,local,v) in enumerate((
                ('created','root',[1]*3,tee1()),('seam','leg2',[1,2,1],dict(tee1(),B2=120.)),
                ('root','root',[2,3,2],changed())),1):
            tips = ((0.,265.),(-253.937134,-177.808695),(274.415935,-192.148106)) if n==3 else (
                (0.,230.),(-183.847763,-183.847763),(219.203102,-219.203102))
            report['installed_rtw'][key] = dict(
                code='CREATED' if n==1 else 'UPDATED',active=origin,revision=n,paths=4,actual=v,
                instances=['kit','a','b','c'],occurrences=['a','b','c'],local=local,
                flat={r:[v['s'],693.990734 if n==3 else 628.768695,v[f'L{i}']]
                      for i,r in enumerate(roles,1) if origin in ('root',r)},
                ends={r:[*point,0.] for r,point in zip(roles,tips)},
                contacts=[v['L']]*3,errors=[.0]*3,warnings=['Стык 1, патрубок 1. Неперекрытый выступ'],
                operations={r:{'shell':r} for r in roles},
                hashes={r:str(i)*64 for i,r in enumerate(('root',*roles))})
        verify_delivery(report)
        for path,value in (('seam.paths',3),('root.local',[2,2,2]),('created.warnings',[]),
                           ('root.ends.leg1',[0.,230.,0.]),('seam.actual.B1',120.),('root.flat',{}),
                           ('root.errors',[0.,0.]),('root.errors',[0.,0.,.1]),('seam.contacts',[6.,5.,6.]),
                           ('seam.operations.leg2',{}),('seam.occurrences',['b','a','c'])):
            data = deepcopy(report)
            node = data['installed_rtw']
            *keys,last = path.split('.')
            for key in keys:
                node = node[key]
            node[last] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                verify_delivery(data)
