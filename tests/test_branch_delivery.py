"""D253 and I253 require two different fittings in the same persisted kit."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.branch_delivery import verify_delivery
from .branch_cases import inset,seated


class BranchDelivery(TestCase):
    def test_dimensions_saddle_cut_lip_and_identity_are_all_required(self):
        state = dict(documents=0,input=True,libraries='1'*64)
        report = dict(version='0.23.0',before=state,after=state.copy(),msi='a'*64,zip='b'*64,
                      installed=5,self_test=[0,0],removed=True,installed_rtw={})
        for n,(key,origin,local,v) in enumerate((
                ('created','root',[1,1],inset()),('seam','tap',[1,2],dict(inset(),B2=75.)),
                ('root','root',[2,3],seated())),1):
            last = n==3
            widths = (1008.135085,442.690595) if last else (942.907960,377.481283)
            report['installed_rtw'][key] = dict(
                code='CREATED' if n==1 else 'UPDATED',active=origin,revision=n,paths=3,actual=v,
                instances=['kit','a','b'],occurrences=['a','b'],local=local,
                flat={r:dict(thickness=v['s'],width=widths[i],error=.00114434,samples=(128,152)[i])
                      for i,r in enumerate(('run','tap')) if origin in ('root',r)},
                ends=dict(run=[v['L1'],0.,0.],tap=[338.423234 if last else 383.205081,v['C'],v['L3']]),
                radii=[68.305886,160.] if last else [63.5,148.],
                contacts=[v['L']]*2,errors=[1e-13,1e-13],warnings=[],
                operations={r:{k:k for k in ('profile','shell','boreTilt','boreSketch','boreCut','borePlane')
                               if k!='borePlane' or r=='run'} for r in ('run','tap')},
                hashes={r:str(i)*64 for i,r in enumerate(('root','run','tap'))})
        verify_delivery(report)
        for path,value in (('seam.actual.B2',20.),('root.local',[2,2]),('root.actual.N',1),
                           ('created.radii',[63.,148.]),('root.radii',[68.305886,158.5]),
                           ('root.ends.tap',[338.423234,20.,330.]),('root.flat.tap.samples',22),
                           ('root.flat.run.error',.011),('seam.flat',{}),('created.flat.tap.width',380.),
                           ('root.errors',[0.]),('root.errors',[.0,.012]),('seam.paths',4)):
            data = deepcopy(report)
            node = data['installed_rtw']
            *keys,last = path.split('.')
            for k in keys:
                node = node[k]
            node[last] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                verify_delivery(data)
        for row in report['installed_rtw'].values():
            del row['operations']['run']['borePlane']
        with self.assertRaises(ValueError):
            verify_delivery(report)
