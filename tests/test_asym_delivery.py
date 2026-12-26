"""Persisted links, folded geometry, creases and both developing operations."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.asym_delivery import verify_delivery
from razvertka.elements.tee_04.adapter import Leg
from .asym_cases import unequal,shifted


class AsymmetricDelivery(TestCase):
    def test_reject_wrong_diameters_ends_links_or_unconfirmed_sheet(self):
        state = dict(documents=0,input=True,libraries='1'*64)
        report = dict(version='0.25.0',before=state,after=state.copy(),msi='a'*64,zip='b'*64,
                      installed=5,self_test=[0,0],removed=True,installed_rtw={})
        for n,(key,origin,local,v) in enumerate((
                ('created','root',[1,1],unequal()),('seam','inclined',[1,2],dict(unequal(),B2=205.)),
                ('root','root',[2,3],shifted())),1):
            x,z,b1,b2,peak,angle,offset,half,step = (
                (-344.043859,240.902103,320.078556,319.963563,240.107815,27.720042,5.236555,159.953584,.121356)
                if n==3 else
                (-291.096888,244.259292,300.120872,299.915670,225.937308,24.558576,-7.242620,149.885553,.245905))
            roles = ('central','inclined')
            report['installed_rtw'][key] = dict(
                code='CREATED' if n==1 else 'UPDATED',active=origin,revision=n,paths=3,actual=v,
                instances=['kit','a','b'],occurrences=['a','b'],local=local,
                flat={r:dict(thickness=v['s'],error=.07966,creases=[0.,1e-8])
                      for r in roles if origin in ('root',r)},
                ends=dict(central=[0.,0.,v['Ltr']],inclined=[x,0.,z]),bases=dict(central=b1,inclined=b2),
                offset=offset,angle=angle,half_chord=half,step=step,join=0.,
                apex=dict.fromkeys(roles,peak),contacts=[v['L']]*2,errors=[2e-5,1e-6],warnings=[],
                operations={r:{k:k for k in Leg.role_types} for r in roles},
                hashes={r:str(i)*64 for i,r in enumerate(('root',*roles))})
        verify_delivery(report)
        for path,value in (('seam.actual.B2',20.),('root.local',[2,2]),('root.actual.Ar',70.),
                           ('created.bases.central',300.),('root.apex.inclined',160.),
                           ('root.ends.central',[246.637868,0.,352.235379]),('root.flat.inclined.creases',[.002,0.]),
                           ('root.flat.central.error',float('nan')),('seam.flat',{}),('root.paths',4),
                           ('root.join',.002),('root.step',0.),('seam.half_chord',0.),('root.angle',27.),
                           ('root.offset',-5.236555),('created.actual.dp',160.),
                           ('root.errors',[0.]),('root.errors',[.0,.012]),('seam.operations.central',{})):
            data = deepcopy(report)
            node = data['installed_rtw']
            *keys,last = path.split('.')
            for k in keys:
                node = node[k]
            node[last] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                verify_delivery(data)
