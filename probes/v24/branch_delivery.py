"""D253 / I253. Install the release and use the same two components for both fits."""
import math

from razvertka.elements.tee_03.adapter import Tee3
from razvertka.elements.tee_03.legs import Run,Tap
from tests.branch_cases import inset,seated
from .branch_trial import measure
from .duck_acceptance import _near
from .duck_probe import require
from .release import run_release
from .paired_delivery import verify_pair,verify_steps,run_steps


VERSION = '0.23.0'
STEPS = (('created',None,inset(),[1,1]),
         ('seam','tap',dict(inset(),B2=75.),[1,2]),
         ('root','root',seated(),[2,3]))


def verify_row(row,v,revision,active,local,first):
    verify_pair(row,v,revision,active,local,first,dict(run=Run.role_types,tap=Tap.role_types))
    d,r,s = v['D'],v['d'],v['s']
    a = math.radians(v['A'])
    q = r/2+v['L4']+s*math.cos(a)/2 if v['N']==1 else r/2-s-s*math.cos(a)/2
    require(len(row['radii'])==2 and _near(row['radii'][0],q)
            and _near(row['radii'][1],d/2-(s if v['N']==1 else 0.)),'Радиусы сопряжения')
    target = (v['L2']+v['L3']/math.tan(a),v['C'],v['L3'])
    require(math.dist(row['ends']['run'],(v['L1'],0.,0.))<=.001
            and math.dist(row['ends']['tap'],target)<=.001,'Положение торцов')
    for role,diameter,count in (('run',d,128),('tap',r,152)):
        if role in row['flat']:
            sheet = row['flat'][role]
            width = math.pi*(diameter-s)+s*math.atan(.35)+v['L']*(1+s/diameter)
            require(sheet['samples']==count and type(sheet['error']) in (float,int)
                    and 0<=sheet['error']<=.01
                    and _near(sheet['thickness'],s) and _near(sheet['width'],width),'Развёртка '+role)


def verify_delivery(report):
    verify_steps(report,VERSION,STEPS,verify_row)


def trial(app,folder,library,driver):
    return run_steps(app,folder,library,driver,Tee3(),STEPS,measure,verify_row)


def run(driver=None):
    return run_release(VERSION,'I253',trial,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
