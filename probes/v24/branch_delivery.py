"""D253 / I253. Install the release and use the same two components for both fits."""
import math

from razvertka.elements.tee_03.adapter import Tee3
from razvertka.elements.tee_03.legs import Run,Tap
from razvertka.kompas_v24.session import connect
from tests.branch_cases import inset,seated
from .branch_trial import measure
from .duck_acceptance import _dimensions,_files,_near
from .duck_probe import launch,require
from .release import command,connected,run_release,verify_package
from .tee_trial import paths


VERSION = '0.23.0'
STEPS = (('created',None,inset(),[1,1]),
         ('seam','tap',dict(inset(),B2=75.),[1,2]),
         ('root','root',seated(),[2,3]))


def verify_row(row,v,revision,active,local,first):
    _dimensions(row['actual'],v,'Врезка')
    _files(row['hashes'],('root','run','tap'))
    require(row['active']==active and row['local']==local and row['revision']==revision
            and row['paths']==3 and row['code']==('CREATED' if revision==1 else 'UPDATED'),
            'Вкладка, результат и ревизии')
    for k,count in (('instances',3),('occurrences',2)):
        require(len(row[k])==len(set(row[k]))==count and all(row[k]),'Повтор связей')
    require(all(first[k]==row[k] for k in ('instances','occurrences','operations'))
            and row['operations'].keys()=={'run','tap'},'Потеряны связи звеньев или операции')
    for role,types in (('run',Run.role_types),('tap',Tap.role_types)):
        ops = row['operations'][role]
        require(ops.keys()==types.keys() and len(set(ops.values()))==len(ops) and all(ops.values()),
                'Потеряны связи врезки')
    require(len(row['contacts'])==2 and all(_near(x,v['L']) for x in row['contacts']),
            'Изменился нахлёст')
    require(len(row['errors'])==2 and all(_near(x,0.) and x>=0 for x in row['errors'])
            and not row['warnings'],'Ошибка контакта')
    require(set(row['flat'])==({'run','tap'} if active=='root' else {active}),'Состав развёрток')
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
    try:
        verify_package(report,VERSION)
        evidence = report['installed_rtw']
        for n,(name,role,v,local) in enumerate(STEPS,1):
            verify_row(evidence[name],v,n,role or 'root',local,evidence['created'])
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError(f'Неполная проверка тройника {exc}') from exc


def trial(app,folder,library,driver):
    folder.mkdir()
    e = Tee3()
    files = paths(folder,e,e.title)
    evidence = {}
    with connected(app,library) as lib:
        for n,(name,role,v,local) in enumerate(STEPS,1):
            status,count,active = command(app,lib,files,role,'UPDATED' if role else 'CREATED',driver)
            with connect(launch(app)):
                row = measure(app,files,e,dict(code=status,paths=count,active=active))
            verify_row(row,v,n,role or 'root',local,evidence.get('created',row))
            evidence[name] = row
    return evidence


def run(driver=None):
    return run_release(VERSION,'I253',trial,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
