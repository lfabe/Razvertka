"""Periodic v24 check using new documents and local copies of verified earlier samples."""
from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.composite.model import KitError

from .duck_acceptance import LEGACY, _hash, _near
from .duck_d05 import _files, _hashes
from .duck_forms import measure as measure_duck
from .duck_legacy import _copy, standalone
from .duck_live import _state
from .duck_probe import RUNS, WindowsCom, digest, guard_path, require
from .duck_trial import write_report
from .elbow_trial import measure as measure_round, paths
from .section_elbow_trial import measure as measure_rect


SECTIONS = {'shaped.rect':231,'shaped.polygon':232,'shaped.flatoval':233}
OLD_PARTS = (*LEGACY,*SECTIONS)
OLD_KITS = {'transition.02':3,'elbow.01':3,'elbow.02':4}
R22_KITS = {**OLD_KITS,'elbow.03':4,'tee.01':3}
PAIRED = ('tee.03','tee.04','tee.05')
R26_KITS = {**R22_KITS,'tee.02':3,**{k:2 for k in PAIRED}}
TRANSITIONS = {'transition.01':'I221','transition.03':'I223'}


def _verify_part(key,row):
    if key in TRANSITIONS:
        from .transition_delivery import verify_rows
        require(_hash(row['old_hash']) and row['old_hash']==row['copy_hash'] and row['links'],
                'Идентичность перехода '+key)
        element = application_catalog().get(key)
        verify_rows([row['current']],element,[(row['expected'],True)],first_revision=2)
        return
    require(row['key']==row['old_key']==key and _hash(row['old_hash'])
            and row['old_hash']==row['copy_hash'] and row['solid'] is True
            and row['flat']==(key!='cone.01') and _near(row.get('before'),6.) and _near(row['after'],7.)
            and row['created']==1 and row['edited']==row['reopened']==2,
            f'Не подтверждена деталь {key}')


def _verify_kit(key,row,n):
    try:
        require(isinstance(row.get('actual'),dict),'Нет размеров сборки '+key)
        layout = application_catalog().get(key).prepare(row['actual'])
        require(len(layout.members)==n,f'Не подтверждены размеры сборки {key}')
    except KitError as exc:
        raise ValueError(f'Неверные размеры сборки {key}') from exc
    # On a saddle or a conical fork there are two independently measured rims
    # on a single joint. For flat mitres we record one plane error per joint.
    required = n if key in PAIRED else len(layout.joints)
    require(row['count']==row['unfolded']==n and row['links'] and row['unchanged']
            and len(row['errors'])==required and all(_near(e,0.) for e in row['errors']),
            f'Не подтверждена сборка {key}')


def _verify(report,parts,kits):
    require(report['before']==report['after'] and report['before']['documents']==0
            and report['before']['input'] and _hash(report['before']['libraries']),'Состояние КОМПАСа')
    require(set(report['parts'])==set(parts) and set(report['kits'])==set(kits),
            'Неполный состав регрессии')
    for key,row in report['parts'].items():
        _verify_part(key,row)
    for key,n in kits.items():
        _verify_kit(key,report['kits'][key],n)


def verify(report):
    _verify(report,OLD_PARTS,OLD_KITS)


def verify_022(report):
    _verify(report,(*OLD_PARTS,*TRANSITIONS),R22_KITS)


def verify_026(report):
    _verify(report,(*OLD_PARTS,*TRANSITIONS),R26_KITS)


def _prior(code,section):
    candidates = sorted(RUNS.glob(code+'-*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    for p in candidates:
        data = json.loads(guard_path(RUNS,p).read_text('utf-8'))
        if section in data and data.get('before')==data.get('after'):
            return p.parent,data[section]
    raise ValueError(f'Нет проверенного образца {code} {section}')


def _assembly(app,folder,key):
    if key=='transition.02':
        parent,row = _prior('D271','regression')
        previous = row['duck']
        source = _files(parent/'regression'/'Утка')
    elif key=='elbow.01':
        parent,row = _prior('D271','inner')
        previous = row['created']
        source = paths(parent/'inner'/'Отвод 271',1,'Отвод 271')
    elif key.startswith('tee.'):
        from . import tee_trial,branch_trial,fork_trial,asym_trial
        number = int(key[-2:])
        measure_tee = {1:tee_trial,2:tee_trial,3:branch_trial,4:fork_trial,5:asym_trial}[number].measure
        parent,row = _prior(f'I{250+number}','installed_rtw')
        previous = row['root']
        tee = application_catalog().get(key)
        source = tee_trial.paths(parent/'installed',tee,tee.title)
    elif key=='elbow.03':
        parent,row = _prior('I273','installed_rtw')
        previous = row['root']
        title = application_catalog().get(key).title
        source = paths(parent/'installed'/title,2,title)
    else:
        parent,previous = _prior('D272','root')
        source = paths(parent/'Отвод 272',2,'Отвод 272')
    folder.mkdir()
    files = {k:folder/v.name for k,v in source.items()}
    for k,path in source.items():
        require(_copy(path,files[k])==previous['hashes'][k],'Изменён образец '+key)
    if key=='transition.02':
        current = measure_duck(app,files,{})
        links = ('ids','instances')
    elif key=='elbow.01':
        current = measure_round(app,files,{})
        links = ('occurrences','instances','operations')
    elif key.startswith('tee.'):
        current = measure_tee(app,files,tee,dict(active='root'))
        links = ('occurrences','instances','operations')
    else:
        current = measure_rect(app,files,application_catalog().get(key),dict(active='root'))
        links = ('occurrences','instances','operations')
    n = len(files)-1
    if 'flat' in current:
        require(set(current['flat'])==set(files)-{'root'},'Состав развёрток '+key)
        cycles = [[v['thickness']] if isinstance(v,dict) else v[:1] for v in current['flat'].values()]
    else:
        cycles = current['cycles']
        if isinstance(cycles,dict):
            cycles = cycles.values()
    actual = current['actual']
    require(actual.keys()==previous['actual'].keys() and all(
        v==actual[k] if isinstance(v,str) else _near(actual[k],v)
        for k,v in previous['actual'].items()),'Размеры архивного комплекта '+key)
    return dict(count=n,errors=current['errors'],actual=actual,
                unfolded=sum(bool(c) and all(_near(v,actual['s']) for v in c) for c in cycles),
                links=all(current[k]==previous[k] for k in links),
                unchanged=_hashes(files)==previous['hashes']==_hashes(source))


def _part(app,folder,key):
    source = None
    if key in TRANSITIONS:
        from razvertka import workflow
        from razvertka.kompas_v24.session import connect
        from .duck_forms import opened
        from .duck_probe import launch
        from .transition_delivery import measure
        parent,old = _prior(TRANSITIONS[key],'installed_rtw')
        previous = old['reopened']
        source = parent/'installed'/'Патрубок.m3d'
        folder.mkdir()
        sample = folder/'old.m3d'
        require(_copy(source,sample)==old['sha256'],'Изменён образец '+key)
        with opened(app,sample,discard=True) as doc,connect(launch(app,doc)) as session:
            current = measure(session,workflow.inspect(session))
        require(digest(source)==old['sha256'],'Изменён оригинал '+key)
        return dict(old_hash=old['sha256'],copy_hash=digest(sample),expected=previous['actual'],
                    current=current,links=all(current[k]==previous[k] for k in ('instance','features','key')))
    if key in SECTIONS:
        parent,checksum = _prior('D'+str(SECTIONS[key]),'sha256')
        source = guard_path(RUNS,parent/'Новое сечение.m3d')
        require(digest(source)==checksum,'Изменён образец '+key)
    return standalone(app,folder,key,source)


def _series(folder,before,code):
    """Resume only this run, validating completed rows before skipping CAD work."""
    marker = guard_path(folder,folder/'session.json')
    header = dict(code=code,before=before)
    if marker.exists():
        require(json.loads(marker.read_text('utf-8'))==header,'Изменился исходный сеанс')
    else:
        require(not any(folder.iterdir()),'Папка контрольного прогона занята')
        with marker.open('x',encoding='utf-8') as stream:
            json.dump(header,stream)
    require(not (folder/'report.json').exists(),'Серия уже завершена')
    return dict(before=before,parts={},kits={})


def _run(code,resume):
    import pythoncom
    import re
    require(code in ('R018','R022','R026'),'Неизвестная серия')
    name = resume or code+'-'+uuid4().hex
    require(re.fullmatch(code+'-[0-9a-f]{32}',name),'Укажите только имя папки незавершённой серии')
    folder = guard_path(RUNS,RUNS/name)
    if not resume:
        folder.mkdir()
    print(folder,flush=True)
    kits = {'R018':OLD_KITS,'R022':R22_KITS,'R026':R26_KITS}[code]
    parts = OLD_PARTS if code=='R018' else (*TRANSITIONS,*OLD_PARTS)
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        app = WindowsCom().attach()
        before = _state()
        require(before['documents']==0 and before['input'],'Занятый сеанс')
        report = _series(folder,before,code)
        for key in (*kits,*parts):
            directory = guard_path(folder,folder/key)
            path = guard_path(folder,directory/'report.json')
            saved = path.is_file()
            if saved:
                row = json.loads(path.read_text('utf-8'))
            else:
                target = directory if not directory.exists() else guard_path(folder,directory/uuid4().hex)
                row = (_assembly if key in kits else _part)(app,target,key)
                require(_state()==before,'Изменился сеанс после '+key)
            if key in kits:
                _verify_kit(key,row,kits[key])
                report['kits'][key] = row
            else:
                _verify_part(key,row)
                report['parts'][key] = row
            if not saved:
                write_report(directory,row)
            print('REUSE' if saved else 'READ',key,flush=True)
        report['after'] = _state()
        _verify(report,parts,kits)
        write_report(folder,report)
        print('PASS',len(parts)+len(kits),folder,flush=True)
    finally:
        pythoncom.CoUninitialize()


def run(code='R018',resume=None):
    import pythoncom
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(_run,code,resume).result()


if __name__=='__main__':
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument('--series',choices=('R018','R022','R026'),default='R018')
    cli.add_argument('--resume')
    args = cli.parse_args()
    run(args.series,args.resume)
