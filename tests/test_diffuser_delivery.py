"""I274 cannot pass on missing kits, rims or native developments."""
from copy import deepcopy
from unittest import TestCase

from probes.v24.diffuser_delivery import verify_delivery
from razvertka.elements.cone_06.adapter import Cone6
from razvertka.elements.cylinder_02.adapter import ObliqueCylinder
from .diffuser_cases import diffuser,resized


def sample():
    state = dict(documents=0,input=True,libraries='1'*64)
    report = dict(version='0.26.0',before=state,after=state.copy(),msi='a'*64,zip='b'*64,
                  installed=5,self_test=[0,0],removed=True,installed_rtw={})
    cones = ('sector01','sector02','sector03')
    roles = ('inlet',*cones,'outlet')
    for n,(key,origin,local,v) in enumerate((
            ('created','root',[1,1,1,1,1],diffuser()),
            ('seam','sector02',[1,1,2,1,1],diffuser(B3=205.)),
            ('root','root',[2,2,3,2,2],dict(resized(),B3=205.))),1):
        x,y,a,b,heights,beta,psi = (
            (459.323503,-162.508117,-271.240216,396.376821,
             [164.337861,303.548415,256.198967,261.740146,159.752547],4.706458,8.764893)
            if n==3 else
            (407.141062,-138.278937,-140.999736,401.627918,
             [139.611126,238.729838,197.552096,198.914889,141.125934],6.134493,7.521659))
        sheets = {r:dict(thickness=v['s']) for r in roles if origin in ('root',r)}
        for r in set(sheets)&set(cones):
            sheets[r].update(error=.002,creases=[])
        report['installed_rtw'][key] = dict(
            code='CREATED' if n==1 else 'UPDATED',active=origin,revision=n,paths=6,actual=v,
            instances=['root',*roles],occurrences=list(roles),local=local,flat=sheets,
            ends=dict(inlet=[x,y,0.],outlet=[a,b,0.]),height=dict(zip(roles,heights)),beta=beta,psi=psi,
            contacts=[v['L']]*5,errors=[0.]*4,rims={r:[.0002,.0001] for r in cones},
            warnings=[f'Стык {i}. Граница' for i in range(1,5)],steps=[[.04,2.1]]*4,
            operations={r:{k:k for k in (Cone6 if r in cones else ObliqueCylinder).role_types}
                        for r in roles},hashes={r:str(i)*64 for i,r in enumerate(('root',*roles))})
    return report


class DiffuserPackage(TestCase):
    def test_reject_wrong_angles_links_missing_development_or_rim(self):
        report = sample()
        verify_delivery(report)
        for path,value in (('seam.actual.B3',20.),('root.local',[2,2]),('root.actual.C',70.),
                           ('created.beta',6.13),('root.height.sector03',160.),('root.psi',7.),
                           ('root.ends.inlet',[407.,0.,0.]),('root.flat.sector01.error',.101),
                           ('root.flat.sector02.thickness',2.),('seam.flat',{}),('root.paths',5),
                           ('root.rims.sector02',[.0002,.00105]),('created.steps',[]),
                           ('root.warnings',[]),('seam.active','root'),('root.errors',[.0]*3),
                           ('root.occurrences',['a']*5),('seam.operations.sector01',{})):
            data = deepcopy(report)
            node = data['installed_rtw']
            *keys,last = path.split('.')
            for k in keys:
                node = node[k]
            node[last] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                verify_delivery(data)
