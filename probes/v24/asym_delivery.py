"""D255 / I255. Tilted and axial cones through the installed RTW."""
import math

from razvertka.elements.tee_04.adapter import Leg
from razvertka.elements.tee_05.adapter import Tee5
from tests.asym_cases import unequal,shifted
from .asym_trial import measure
from .duck_acceptance import _near
from .duck_probe import require
from .paired_delivery import verify_pair,verify_steps,run_steps
from .release import run_release


VERSION = '0.25.0'
STEPS = (('created',None,unequal(),[1,1]),
         ('seam','inclined',dict(unequal(),B2=205.),[1,2]),
         ('root','root',shifted(),[2,3]))


def verify_row(row,v,revision,active,local,first):
    roles = dict(central=Leg.role_types,inclined=Leg.role_types)
    verify_pair(row,v,revision,active,local,first,roles)
    x,z,b1,b2,peak,e,offset,half,step = (
        (-344.043859,240.902103,320.078556,319.963563,240.107815,27.720042,5.236555,159.953584,.121356)
        if revision==3 else
        (-291.096888,244.259292,300.120872,299.915670,225.937308,24.558576,-7.242620,149.885553,.245905))
    for role,base,end in (('central',b1,(0.,0.,v['Ltr'])),('inclined',b2,(x,0.,z))):
        require(math.dist(row['ends'][role],end)<=.001 and _near(row['bases'][role],base)
                and _near(row['apex'][role],peak),'Положение '+role)
    require(_near(row['offset'],offset) and _near(row['angle'],e)
            and _near(row['half_chord'],half) and _near(row['step'],step)
            and 0<=row['join']<=.001,'Сечение и уступ')
    for role,sheet in row['flat'].items():
        require(_near(sheet['thickness'],v['s']) and len(sheet['creases'])==2
                and all(0<=d<=.001 for d in sheet['creases'])
                and type(sheet['error']) in (float,int) and 0<=sheet['error']<=.1,
                'Развёртка '+role)


def verify_delivery(report):
    verify_steps(report,VERSION,STEPS,verify_row)


def trial(app,folder,library,driver):
    return run_steps(app,folder,library,driver,Tee5(),STEPS,measure,verify_row)


def run(driver=None):
    return run_release(VERSION,'I255',trial,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
