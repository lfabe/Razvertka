"""Installed two-member fittings. Keep identity checks common to each release."""
from razvertka.kompas_v24.session import connect
from .duck_acceptance import _dimensions,_files,_near
from .duck_probe import launch,require
from .release import command,connected,verify_package
from .tee_trial import paths


def verify_pair(row,v,revision,active,local,first,roles):
    _dimensions(row['actual'],v,'Тройник')
    _files(row['hashes'],('root',*roles))
    require(row['active']==active and row['local']==local and row['revision']==revision
            and row['paths']==3 and row['code']==('CREATED' if revision==1 else 'UPDATED'),
            'Вкладка, результат и ревизии')
    for k,count in (('instances',3),('occurrences',2)):
        require(len(row[k])==len(set(row[k]))==count and all(row[k]),'Повтор связей')
    require(all(first[k]==row[k] for k in ('instances','occurrences','operations'))
            and row['operations'].keys()==set(roles),'Потеряны связи звеньев или операции')
    for role,types in roles.items():
        ops = row['operations'][role]
        require(ops.keys()==types.keys() and len(set(ops.values()))==len(ops) and all(ops.values()),
                'Потеряны связи операций')
    require(len(row['contacts'])==2 and all(_near(x,v['L']) for x in row['contacts']),
            'Изменился нахлёст')
    require(len(row['errors'])==2 and all(_near(x,0.) and x>=0 for x in row['errors'])
            and not row['warnings'],'Ошибка контакта')
    require(set(row['flat'])==(set(roles) if active=='root' else {active}),'Состав развёрток')


def verify_steps(report,version,steps,verify_row):
    try:
        verify_package(report,version)
        evidence = report['installed_rtw']
        for n,(name,role,v,local) in enumerate(steps,1):
            verify_row(evidence[name],v,n,role or 'root',local,evidence['created'])
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError(f'Неполная проверка тройника {exc}') from exc


def run_steps(app,folder,library,driver,e,steps,measure,verify_row):
    folder.mkdir()
    files = paths(folder,e,e.title)
    evidence = {}
    with connected(app,library) as lib:
        for n,(name,role,v,local) in enumerate(steps,1):
            status,count,active = command(app,lib,files,role,'UPDATED' if role else 'CREATED',driver)
            with connect(launch(app)):
                row = measure(app,files,e,dict(code=status,paths=count,active=active))
            verify_row(row,v,n,role or 'root',local,evidence.get('created',row))
            evidence[name] = row
    return evidence
