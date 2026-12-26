"""D251. Check a straight branch angle and a lap crossing a joint boundary."""
from dataclasses import replace
import math
from pathlib import Path
from uuid import uuid4

import ruled_lap_v24 as cad
from razvertka.catalog import application_catalog
from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture,validate_change
from razvertka.composite.model import KitError
from razvertka.elements.tee_01.adapter import Tee1
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.session import connect
from razvertka.kompas_v24.storage import resolve_roles
from tests.tee_cases import tee1
from .duck_acceptance import _dimensions,_files,_near
from .duck_d03 import TrialBackend
from .duck_d05 import _hashes
from .duck_forms import opened
from .duck_inspect import _window
from .duck_live import _state
from .duck_probe import RUNS,check_session,guard_path,launch,require
from .duck_trial import write_report
from .elbow_trial import read_kit


def paths(parent,element,name):
    folder = guard_path(parent,parent/name)
    return {'root':folder/f'{name}.a3d',**{
        r:folder/f'{name} — {title}.m3d' for r,title in element.suffixes().items()}}


def flatten(app,path,member,m):
    api = cad.WindowsCom()
    with opened(app,path,discard=True) as doc:
        top = api.query(doc,'IKompasDocument3D').TopPart
        root = api.query(top,'IFeature7')
        unfold = api.query(top,'ISheetMetalContainer').SheetMetalBendUnfoldParameters
        child = read_envelope(doc)
        objects = resolve_roles(doc,child.record)
        p = application_catalog().get(member.key).unpack(child.record).geometry
        if member.key=='tee.02.leg':
            from razvertka.elements.tee_02 import model
            p = replace(p,shift=m.shift)
        else:
            from razvertka.elements.cylinder_04 import model
            p = replace(p,margin=m.margin)
        require(child.role==member.role and not unfold.Unfold and root.Valid,'Проверьте звено')
        model.check_folded(api,top,objects,p)
        unfold.Unfold = True
        require(unfold.Unfold and root.Valid,'Отказ развёртки')
        model.check_development(api,top,p)
        b = math.radians(member.inputs['B'])
        c,s = math.cos(b),math.sin(b)
        points = (cad.coords(v.GetPoint()) for v in cad.model_objects(api,root,8,'IVertex')
                  if v.IsTopologyVertex)
        vertices = [(x*c+y*s,y*c-x*s,z) for x,y,z in points]
        def span(i):
            line = [point[i] for point in vertices]
            return max(line)-min(line)
        unfold.Unfold = False
        require(not unfold.Unfold and root.Valid,'Отказ сворачивания')
        model.check_folded(api,top,objects,p)
        return [span(0),span(1),span(2)]


def measure(app,files,element,row):
    layout,snap = read_kit(app,files,row,element)
    row['flat'] = {m.role:flatten(app,files[m.role],m,snap.measurements[m.role])
                   for m in layout.members if row['active'] in ('root',m.role)}
    row['ends'] = {r:p.pose.point((0.,0.,snap.measurements[r].margin+snap.measurements[r].H))
                   for r,p in snap.placements.items()}
    require(row['hashes']==_hashes(files),'Разгибание изменило файлы.')
    return row


def verify_row(row,element,expected,revision,active,local,first):
    order = tuple(element.suffixes())
    _dimensions(row['actual'],expected,element.key)
    _files(row['hashes'],('root',*order))
    require(row['active']==active and row['local']==local and row['revision']==revision and
            row['code']==('CREATED' if revision==1 else 'UPDATED'),'Вкладка, результат и ревизии')
    for k,count in (('instances',4),('occurrences',3)):
        require(len(row[k])==len(set(row[k]))==count and all(row[k]),'Неуникальные связи')
    require(set(row['operations'])==set(order) and all(row['operations'].values())
            and all(first[k]==row[k] for k in ('instances','occurrences','operations')),
            'Потеряны связи звеньев или операции')
    require(len(row['contacts'])==3 and all(_near(v,expected['L']) for v in row['contacts']),
            'Изменился нахлёст')
    require(len(row['errors'])==3 and all(_near(v,0.) for v in row['errors']),'Ошибка стыков')
    require(set(row['flat'])==(set(order) if active=='root' else {active}),'Состав развёрток')
    d,s = expected['D'],expected['s']
    if expected['basis']=='inner':
        d += 2*s
    width = math.pi*(d-s)+math.atan(.35)*s+expected['L']*(1+s/d)
    spatial = element.key=='tee.02'
    if spatial:
        directions = ((0.,0.,1.),(0.,-1.,0.),(1.,0.,0.))
    else:
        a = math.radians(expected['A']/2)
        directions = ((0.,1.,0.),(-math.sin(a),-math.cos(a),0.),(math.sin(a),-math.cos(a),0.))
    for i,(role,axis) in enumerate(zip(order,directions),1):
        length = expected[f'L{i}']
        require(math.dist(row['ends'][role],tuple(t*length for t in axis))<=.001,'Положение торца')
        if role in row['flat']:
            thickness,blank,height = row['flat'][role]
            # If the raised lip lies on 315°, its outer radius sets the peak.
            radius = d/2
            if spatial and (315.-expected[f'B{i}'])%360 <= math.degrees(expected['L']/radius):
                radius += s
            high = length+radius/math.sqrt(2) if spatial else length
            require(_near(thickness,s) and _near(blank,width) and _near(height,high),'Габарит листа')
    require(row['warnings'] and all('Неперекрытый выступ' in w for w in row['warnings']),
            'Предупреждения о разнесённых швах')


def run():
    app = cad.WindowsCom().attach()
    check_session(app)
    e = Tee1()
    v = dict(tee1(),A=180.,B1=88.,basis='inner',D=196.)
    with connect(launch(app)) as lease:
        report = dict(before=_state(),version=list(app.GetSystemVersion()[1:]))
        folder = guard_path(RUNS,RUNS/('D251-'+uuid4().hex))
        folder.mkdir()
        name = 'Тройник 251'
        print(folder,flush=True)
        files = paths(folder,e,name)
        b = TrialBackend(lease)
        root = create(b,e,v,folder,name)
        with b.session.exclusive(files['root'].parent):
            h = b.session.activate('root')
            require(h.expected_path==files['root'] and read_envelope(h.document)==root,'Сборка')
            b.session.close(h)
        first = measure(app,files,e,dict(active='root',code='CREATED'))
        verify_row(first,e,v,1,'root',[1,1,1],first)
        report['created'] = first
        with _window(app,files,'leg1') as backend:
            snap = capture(backend,e)
            try:
                validate_change(snap,dict(B2=41.))
            except KitError as exc:
                require(exc.code=='FORBIDDEN' and _hashes(files)==first['hashes'],'Отказ изменил файлы')
            else:
                raise ValueError('Разрешено менять соседний шов.')
            outcome = edit(backend,snap,dict(B1=45.))
            require(outcome.code=='UPDATED',str(outcome))
            require(Path(app.ActiveDocument.PathName)==files['leg1'],'Не восстановлена вкладка')
        row = measure(app,files,e,dict(active='leg1',code=outcome.code))
        verify_row(row,e,dict(v,B1=45.),2,'leg1',[2,1,1],first)
        report.update(seam=row,after=_state())
        require(report['before']==report['after'],'Не восстановлен сеанс.')
        write_report(folder,report)
        print('PASS D251',folder,flush=True)


if __name__=='__main__':
    run()
