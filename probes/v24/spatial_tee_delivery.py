"""One D252/I252 kit for the installed UI, cut boundary and all native checks."""
from functools import partial

from razvertka.elements.tee_02.adapter import Tee2
from razvertka.elements.tee_02.leg import CornerCylinder
from tests.tee_cases import tee2, changed2
from .duck_probe import require
from .release import run_release
from .tee_delivery import trial, verify_delivery as verify_tee
from .tee_trial import paths


VERSION = '0.22.0'
STEPS = (('created',None,{},[1,1,1]),
         ('seam','leg2',dict(B2=133.),[1,2,1]),
         ('root','root',changed2(),[2,3,2]))


def verify_delivery(report):
    verify_tee(report,VERSION,Tee2(),tee2,STEPS)
    for name,*_ in STEPS:
        row = report['installed_rtw'][name]
        for ops in row['operations'].values():
            require(isinstance(ops,dict) and ops.keys()==CornerCylinder.role_types.keys()
                    and len(set(ops.values()))==len(ops) and all(ops.values()),'Связи обоих срезов')
        require(all('к оси звена' in w for w in row['warnings']),'Базис предупреждения')


def run(driver=None):
    sample = partial(trial,element=Tee2(),initial=tee2,steps=STEPS)
    return run_release(VERSION,'I252',sample,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
