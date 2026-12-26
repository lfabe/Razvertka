"""D252 / I252 validate measurements of one installed kit including a crossing seam."""
from copy import deepcopy
from math import sqrt
from unittest import TestCase

from probes.v24.spatial_tee_delivery import verify_delivery
from .tee_cases import tee2, changed2


class SpatialDelivery(TestCase):
    def test_unequal_axis_lengths_and_raised_cut_peaks(self):
        state = dict(documents=0,input=True,libraries='1'*64)
        report = dict(version='0.22.0',before=state,after=state.copy(),msi='a'*64,zip='b'*64,
                      installed=5,self_test=[0,0],removed=True,installed_rtw={})
        roles = ('leg1','leg2','leg3')
        for n,(key,origin,local,v) in enumerate((
                ('created','root',[1]*3,tee2()),('seam','leg2',[1,2,1],dict(tee2(),B2=133.)),
                ('root','root',[2,3,2],changed2())),1):
            peak = v['D']/sqrt(8)
            report['installed_rtw'][key] = dict(
                code='CREATED' if n==1 else 'UPDATED',active=origin,revision=n,paths=4,actual=v,
                instances=['kit','a','b','c'],occurrences=['a','b','c'],local=local,
                flat={r:[v['s'],693.990734 if n==3 else 628.768695,v[f'L{i}']+peak]
                      for i,r in enumerate(roles,1) if origin in ('root',r)},
                ends={'leg1':[0.,0.,v['L1']],'leg2':[0.,-v['L2'],0.],'leg3':[v['L3'],0.,0.]},
                contacts=[v['L']]*3,errors=[.0]*3,warnings=['Стык 1. Неперекрытый выступ к оси звена 3'],
                operations={r:{k:k for k in ('profile','shell','slopeSketch','slopeCut',
                                            'lowerPlane','lowerSketch','lowerCut')} for r in roles},
                hashes={r:str(i)*64 for i,r in enumerate(('root',*roles))})
        verify_delivery(report)
        for path,value in (('seam.actual.B2',120.),('root.local',[2,2,2]),
                           ('created.ends.leg2',[0.,260.,0.]),('root.ends.leg1',[0.,265.,0.]),
                           ('root.flat.leg2',[1.5,693.990734,310.]),('seam.flat',{}),
                           ('root.errors',[0.,0.]),('root.errors',[0.,0.,.012])):
            data = deepcopy(report)
            node = data['installed_rtw']
            *keys,last = path.split('.')
            for key in keys:
                node = node[key]
            node[last] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                verify_delivery(data)
        for row in report['installed_rtw'].values():
            del row['operations']['leg1']['lowerCut']
        with self.assertRaises(ValueError):
            verify_delivery(report)
