"""D274 and I274 on one installed copy, exercising both RTW commands."""
import math

from razvertka.elements.cone_06.adapter import Cone6
from razvertka.elements.cylinder_02.adapter import ObliqueCylinder
from razvertka.elements.elbow_01.geometry import roles
from razvertka.elements.elbow_04.adapter import Diffuser
from razvertka.kompas_v24.session import connect
from tests.diffuser_cases import diffuser,resized
from .diffuser_trial import measure
from .duck_acceptance import _dimensions,_files,_near
from .duck_probe import launch,require
from .elbow_trial import paths
from .release import command,connected,run_release,verify_package


VERSION = '0.26.0'
STEPS = (('created',None,diffuser(),[1,1,1,1,1]),
         ('seam','sector02',diffuser(B3=205.),[1,1,2,1,1]),
         ('root','root',dict(resized(),B3=205.),[2,2,3,2,2]))


def verify_row(row,v,revision,active,local,first):
    order = roles(v['m'])
    cones = order[1:-1]
    _dimensions(row['actual'],v,'Отвод 274')
    _files(row['hashes'],('root',*order))
    require(row['active']==active and row['local']==local and row['revision']==revision
            and row['paths']==6 and row['code']==('CREATED' if revision==1 else 'UPDATED'),
            'Пути, вкладка и ревизии')
    for k,count in (('instances',6),('occurrences',5)):
        require(len(row[k])==len(set(row[k]))==count and all(row[k]),'Повтор связей')
    require(all(first[k]==row[k] for k in ('instances','occurrences','operations'))
            and row['operations'].keys()==set(order),'Потеряны связи звеньев или операции')
    for role,ops in row['operations'].items():
        types = (Cone6 if role in cones else ObliqueCylinder).role_types
        require(ops.keys()==types.keys() and len(set(ops.values()))==len(ops) and all(ops.values()),
                'Потеряны связи операций '+role)
    require(len(row['contacts'])==5 and all(_near(x,v['L']) for x in row['contacts']),
            'Изменился нахлёст')
    require(len(row['errors'])==4 and all(_near(x,0.) and x>=0 for x in row['errors']),
            'Ошибка плоскостей')
    require(set(row['rims'])==set(cones) and all(len(pair)==2 and all(0<=e<=.001 for e in pair)
            for pair in row['rims'].values()),'Ошибка кромки конуса')
    require(len(row['steps'])==4 and all(0<inner<lip and v['s']<=lip<2*v['s']
            for inner,lip in row['steps']) and all(any(msg.startswith(f'Стык {i}.')
            for msg in row['warnings']) for i in range(1,5)),'Нет оценки уступов')
    beta,psi,H,entry,exit_point = (
        (4.706458,8.764893,[164.337861,303.548415,256.198967,261.740146,159.752547],
         (459.323503,-162.508117,0.),(-271.240216,396.376821,0.))
        if revision==3 else
        (6.134493,7.521659,[139.611126,238.729838,197.552096,198.914889,141.125934],
         (407.141062,-138.278937,0.),(-140.999736,401.627918,0.)))
    require(abs(row['beta']-beta)<1e-6 and abs(row['psi']-psi)<1e-6 and
            all(_near(row['height'][r],h) for r,h in zip(order,H)) and
            math.dist(row['ends']['inlet'],entry)<=.001 and
            math.dist(row['ends']['outlet'],exit_point)<=.001,'Углы, длины и торцы')
    require(set(row['flat'])==(set(order) if active=='root' else {active}),'Состав развёрток')
    for r,sheet in row['flat'].items():
        require(_near(sheet['thickness'],v['s']) and (r not in cones or
                (sheet['creases']==[] and 0<=sheet['error']<=.1)),'Развёртка '+r)


def verify_delivery(report):
    try:
        verify_package(report,VERSION)
        rows = report['installed_rtw']
        for n,(name,role,v,local) in enumerate(STEPS,1):
            verify_row(rows[name],v,n,role or 'root',local,rows['created'])
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError(f'Неполная проверка диффузора {exc}') from exc


def trial(app,folder,library,driver):
    folder.mkdir()
    e = Diffuser()
    files = paths(folder/e.title,3,e.title)
    rows = {}
    with connected(app,library) as lib:
        for n,(name,role,v,local) in enumerate(STEPS,1):
            status,count,active = command(app,lib,files,role,'UPDATED' if role else 'CREATED',driver)
            with connect(launch(app)):
                row = measure(app,files,e,dict(code=status,paths=count,active=active))
            verify_row(row,v,n,role or 'root',local,rows.get('created',row))
            rows[name] = row
    return rows


def run(driver=None):
    return run_release(VERSION,'I274',trial,verify_delivery,driver)


if __name__=='__main__':
    raise SystemExit(run())
