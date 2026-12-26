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
from .section_elbow_trial import RectElbow, measure as measure_rect


SECTIONS = {'shaped.rect':231,'shaped.polygon':232,'shaped.flatoval':233}
OLD_PARTS = (*LEGACY,*SECTIONS)
OLD_KITS = {'transition.02':3,'elbow.01':3,'elbow.02':4}


def verify(report):
    require(report['before']==report['after'] and report['before']['documents']==0
            and report['before']['input'] and _hash(report['before']['libraries']),'Состояние КОМПАСа')
    require(set(report['parts'])==set(OLD_PARTS) and set(report['kits'])==set(OLD_KITS),
            'Неполный состав регрессии')
    for key,row in report['parts'].items():
        require(row['key']==row['old_key']==key and _hash(row['old_hash'])
                and row['old_hash']==row['copy_hash'] and row['solid'] is True
                and row['flat']==(key!='cone.01') and _near(row.get('before'),6.) and _near(row['after'],7.)
                and row['created']==1 and row['edited']==row['reopened']==2,
                f'Не подтверждена деталь {key}')
    registry = application_catalog()
    for key,n in OLD_KITS.items():
        row = report['kits'][key]
        try:
            require(isinstance(row.get('actual'),dict) and len(registry.get(key).prepare(row['actual']).members)==n,
                    f'Не подтверждены размеры сборки {key}')
        except KitError as exc:
            raise ValueError(f'Неверные размеры сборки {key}') from exc
        require(row['count']==row['unfolded']==n and row['links'] and row['unchanged']
                and len(row['errors'])==n-1 and all(_near(e,0.) for e in row['errors']),
                f'Не подтверждена сборка {key}')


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
    else:
        current = measure_rect(app,files,RectElbow(),dict(active='root'))
        links = ('occurrences','instances','operations')
    n = len(files)-1
    if 'flat' in current:
        cycles = [v[:1] for v in current['flat'].values()]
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


def _run():
    import pythoncom
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        app = WindowsCom().attach()
        folder = guard_path(RUNS,RUNS/('R018-'+uuid4().hex))
        folder.mkdir()
        print(folder,flush=True)
        report = dict(before=_state(),parts={},kits={})
        require(report['before']['documents']==0 and report['before']['input'],'Занятый сеанс')
        for key in OLD_KITS:
            report['kits'][key] = _assembly(app,folder/key,key)
            require(_state()==report['before'],'Изменился сеанс после '+key)
            write_report(folder/key,report['kits'][key])
            print('READ',key,flush=True)
        for key in OLD_PARTS:
            source = None
            if key in SECTIONS:
                parent,checksum = _prior('D'+str(SECTIONS[key]),'sha256')
                source = guard_path(RUNS,parent/'Новое сечение.m3d')
                require(digest(source)==checksum,'Изменён образец '+key)
            report['parts'][key] = standalone(app,folder/key,key,source)
            require(_state()==report['before'],'Изменился сеанс после '+key)
            write_report(folder/key,report['parts'][key])
            print('READ',key,flush=True)
        report['after'] = _state()
        verify(report)
        write_report(folder,report)
        print('PASS 17',folder,flush=True)
    finally:
        pythoncom.CoUninitialize()


def run():
    import pythoncom
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(_run).result()


if __name__=='__main__':
    run()
