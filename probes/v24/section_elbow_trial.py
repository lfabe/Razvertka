"""D272. Verify new external profiled sections in the native assembly and in the flat."""
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import ruled_lap_v24 as cad
from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture, validate_change
from razvertka.composite.model import KitError
from razvertka.elements.elbow_01.geometry import roles
from razvertka.elements.elbow_02.adapter import RectElbow
from razvertka.elements.section_model import verify_flat, verify_folded
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.session import connect
from razvertka.kompas_v24.storage import resolve_roles
from tests.section_elbow_cases import nominal
from .duck_acceptance import _dimensions, _files, _near
from .duck_d03 import TrialBackend
from .duck_d05 import _hashes
from .duck_forms import opened
from .duck_inspect import _window
from .duck_live import _state
from .duck_probe import RUNS, check_session, guard_path, launch, require
from .duck_trial import write_report
from .elbow_trial import _restart, paths, read_kit


def flatten(app,path,element,member,measured):
    api = cad.WindowsCom()
    with opened(app,path,discard=True) as doc:
        top = api.query(doc,'IKompasDocument3D').TopPart
        feat = api.query(top,'IFeature7')
        unfold = api.query(top,'ISheetMetalContainer').SheetMetalBendUnfoldParameters
        child = read_envelope(doc)
        objects = resolve_roles(doc,child.record)
        p = replace(element.pipe.unpack(child.record).geometry,shift=measured.shift)
        require(child.role==member.role and not unfold.Unfold,'Неверное звено или состояние')
        verify_folded(api,top,objects,p)
        unfold.Unfold = True
        require(unfold.Unfold,'Отказ разгибания')
        verify_flat(api,top,p)
        vertices = [cad.coords(v.GetPoint()) for v in cad.model_objects(api,feat,8,'IVertex')
                    if v.IsTopologyVertex]
        def span(i):
            coords = [v[i] for v in vertices]
            return max(coords)-min(coords)
        unfold.Unfold = False
        require(not unfold.Unfold,'Отказ сворачивания')
        verify_folded(api,top,objects,p)
        return [span(0),span(1)]


def measure(app,files,element,row):
    layout,snap = read_kit(app,files,row,element)
    row['flat'] = {m.role:flatten(app,files[m.role],element,m,snap.measurements[m.role])
                   for m in layout.members if row['active'] in ('root',m.role)}
    require(row['hashes']==_hashes(files),'Разгибание изменило документы.')
    return row


def verify_row(row,element,expected,revision,active,local,first):
    layout = element.prepare(expected)
    order = roles(expected['m'])
    n = len(order)
    _dimensions(row['actual'],expected,element.key)
    _files(row['hashes'],('root',*order))
    require(row['active']==active and row['local']==local and row['revision']==revision and
            row['code']==('CREATED' if revision==1 else 'UPDATED'),'Вкладка, результат и ревизии')
    for k,count in (('instances',n+1),('occurrences',n)):
        require(len(row[k])==len(set(row[k]))==count and all(row[k]),'Неуникальные связи')
    require(set(row['operations'])==set(order) and all(row['operations'].values())
            and all(first[k]==row[k] for k in ('instances','occurrences','operations')),
            'Потеряны связи звеньев или операции')
    require(len(row['contacts'])==n and all(_near(v,expected['L']) for v in row['contacts']),
            'Изменился нахлёст')
    require(len(row['errors'])==n-1 and all(_near(v,0.) for v in row['errors']),'Ошибка стыков')
    require(set(row['flat'])==(set(order) if active=='root' else {active}),'Состав развёрток')
    for m in layout.members:
        if m.role in row['flat']:
            thickness,length = row['flat'][m.role]
            p = element.pipe.prepare(dict(m.inputs)).geometry
            require(_near(thickness,p.s) and _near(length,p.blank_length),'Развёртка и толщина')
    joints = {i for i in range(1,n) if expected[f'P{i}']!=expected[f'P{i+1}']}
    require(len(row['warnings'])==4*len(joints) and all(
        sum(w.startswith(f'Стык {i},') and side in w and 'мм по Z' in w
            for w in row['warnings'])==2 for i in joints for side in ('снаружи','изнутри')),
        'Нет ожидаемых предупреждений о ступеньках')


def run(number,element,values,root_change):
    app = cad.WindowsCom().attach()
    check_session(app)
    # Keep the outer STA and command lock until the final readback.
    with connect(launch(app)) as lease:
        _exercise(lease,number,element,values,root_change)


def _exercise(lease,number,element,values,root_change):
    app = lease._app
    report = dict(before=_state(),version=list(app.GetSystemVersion()[1:]))
    folder = guard_path(RUNS,RUNS/(f'D{number}-'+uuid4().hex))
    folder.mkdir()
    name = f'Отвод {number}'
    print(folder,flush=True)
    files = paths(guard_path(folder,folder/name),values['m'],name)
    b = TrialBackend(lease)
    root = create(b,element,values,folder,name)
    with b.session.exclusive(files['root'].parent):
        h = b.session.activate('root')
        require(h.expected_path==files['root'] and read_envelope(h.document)==root,'Сборка')
        b.session.close(h)
    first = measure(app,files,element,dict(active='root',code='CREATED'))
    verify_row(first,element,values,1,'root',[1]*4,first)
    report['created'] = first
    for key,rev,role,changes,local in (('seam',2,'sector02',dict(P3=17.),[1,1,2,1]),
                                       ('root',3,'root',root_change,[2,2,3,2])):
        values = dict(values,**changes)
        with _window(app,files,role) as backend:
            snap = capture(backend,element)
            if role!='root':
                try:
                    validate_change(snap,dict(P2=3.))
                except KitError:
                    require(_hashes(files)==first['hashes'],'Отказ изменил файлы')
                else:
                    raise ValueError('Разрешено менять соседний шов.')
            outcome = edit(backend,snap,values if role=='root' else changes)
            require(outcome.code=='UPDATED',str(outcome))
            require(Path(app.ActiveDocument.PathName)==files[role],'Не восстановлена вкладка')
        row = measure(app,files,element,dict(active=role,code=outcome.code))
        verify_row(row,element,values,rev,role,local,first)
        report[key] = row
    report['restored'] = _restart(app,files,values['m'],element)
    report['after'] = _state()
    require(report['before']==report['after'] and report['restored']==report['root']['hashes'],
            'Не восстановлены сеанс или файлы.')
    write_report(folder,report)
    print('PASS',number,folder,flush=True)


if __name__=='__main__':
    run(272,RectElbow(),nominal(),dict(C=105.,A=216.,B=176.,basis='inner',R=355.,
                                      L1=120.,L2=95.,L=7.,Rv=9.,P1=-12.))
