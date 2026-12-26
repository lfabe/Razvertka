"""D254 / I254. The symmetric fork through the installed commands."""
import math

from razvertka.elements.tee_04.adapter import Leg,Tee4
from tests.fork_cases import symmetric,turned
from .duck_acceptance import _near
from .duck_probe import require
from .fork_trial import measure
from .paired_delivery import verify_pair,verify_steps,run_steps
from .release import run_release


VERSION = '0.24.0'
STEPS = (('created',None,symmetric(),[1,1]),
         ('seam','left',dict(symmetric(),B1=205.),[2,1]),
         ('root','root',turned(),[3,2]))


def verify_row(row,v,revision,active,local,first):
    verify_pair(row,v,revision,active,local,first,dict(left=Leg.role_types,right=Leg.role_types))
    # Dimensions obtained independently from the quartic in the drawing.
    x,z,base,peak = ((246.637868,352.235379,320.078556,226.363391) if revision==3 else
                     (200.,346.410162,300.120872,230.265187))
    for role,sign in (('left',-1),('right',1)):
        require(math.dist(row['ends'][role],(sign*x,0.,z))<=.001 and
                _near(row['bases'][role],base) and _near(row['apex'][role],peak),'Положение '+role)
    for role,sheet in row['flat'].items():
        require(_near(sheet['thickness'],v['s']) and len(sheet['creases'])==2
                and all(0<=d<=.001 for d in sheet['creases'])
                and type(sheet['error']) in (float,int) and 0<=sheet['error']<=.1,
                'Развёртка '+role)


def verify_delivery(report):
    verify_steps(report,VERSION,STEPS,verify_row)


def trial(app,folder,library,driver):
    return run_steps(app,folder,library,driver,Tee4(),STEPS,measure,verify_row)


def run(driver=None):
    return run_release(VERSION,'I254',trial,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
