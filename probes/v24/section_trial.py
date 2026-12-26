"""Native v24 trials on disposable, single-document pipes with a fixed section."""
from contextlib import ExitStack
from dataclasses import replace
import math
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from razvertka import workflow
from razvertka.catalog import application_catalog
from razvertka.commands import execute
from razvertka.elements.cylinder_02.model import _contour
from razvertka.kompas_v24.session import connect
from razvertka.kompas_v24.tree import _items
from razvertka.kompas_v24.update import UNDO, UpdateError
from ruled_lap_v24 import WindowsCom, coords, model_objects
from .duck_forms import _page, opened
from .duck_legacy import _solid
from .duck_live import _state
from .duck_probe import RUNS, check_session, digest, guard_path, launch, require
from .duck_trial import write_report


def verify_rows(rows, element, cases):
    require(len(rows)==len(cases) and rows, 'Не хватает состояний детали')
    root = rows[0]
    features = root['features']
    require(features.keys()==element.role_types.keys() and all(features.values())
            and len(set(features.values()))==len(features) and root['instance'], 'Ссылки на операции')
    for i, (row,(values,flat)) in enumerate(zip(rows,cases),1):
        p = element.prepare(values).geometry
        require(row['instance']==root['instance'] and row['features']==features and row['revision']==i
                and row['flat'] is flat and row['solid'] is True and row['key']==element.key,
                f'Изменились связи или состояние в ревизии {i}')
        actual = row['actual']
        for angle in ('C1','C2'):
            slope = math.tan(math.radians(values[angle]))
            observed = math.tan(math.radians(actual.get(angle,math.nan)))
            require(abs(slope-observed)*(p.A+p.s)<=.001, f'Смещение кромки среза {angle}')
        require(actual.keys()==values.keys() and actual['basis']==values['basis']
                and all(abs(actual[k]-values[k])<=.001 for k in element.dimensions)
                and abs(row['length']-p.blank_length)<=.001 and abs(row['thickness']-p.s)<=.001,
                f'Ошибочные размеры в ревизии {i}')


def measure(session, snapshot):
    com = WindowsCom()
    q = com.query
    doc = session.document
    session.assert_current()
    record = snapshot.record
    m = snapshot.measurement
    require(m.complete and not m.changes, f'Размеры не подтверждены {m}')
    actual = dict(basis=m.basis, **{k:getattr(m,k) for k in snapshot.element.dimensions})
    top = q(doc,'IKompasDocument3D').TopPart
    params = q(top,'ISheetMetalContainer').SheetMetalBendUnfoldParameters
    require(params.IsCreated and params.Unfold==m.unfolded, 'Состояние развёртки')
    solid = _solid(com,doc)
    if not m.unfolded:
        params.Unfold = True
    require(params.Unfold, 'Не открылась развёртка')
    vertices = [coords(v.GetPoint()) for v in model_objects(com,q(top,'IFeature7'),8,'IVertex')
                if v.IsTopologyVertex]
    spans = [max(axis)-min(axis) for axis in zip(*vertices)]
    require(len(spans)==3 and all(math.isfinite(d) and d>0. for d in spans), 'Вершины листа')
    if not m.unfolded:
        params.Unfold = False
        require(not params.Unfold, 'Не вернулась обечайка')
    session.assert_current()
    print('measured', record.revision, actual, spans, flush=True)
    return dict(key=record.element, instance=record.instance, revision=record.revision,
                features=record.features, actual=actual, flat=m.unfolded, solid=solid,
                thickness=spans[0], length=spans[1])


def ask_form(key, values, flat, *, cancel=False):
    def ask(kind, prompt):
        require(kind=='form', f'Лишний запрос {kind}')
        with _page(prompt,key) as (window, reply):
            c, root = window.controls, window.root
            require(window.toggle.winfo_ismapped(), 'Нет флажка штатной развёртки')
            initial = c.params
            c.inner.set(not c.inner.get())
            root.update()
            require(c.params is not None and abs(initial.blank_length-c.params.blank_length)<.001,
                    'Смена базы изменила длину развёртки')
            c.inner.set(values['basis']==c.page.bases[1])
            c.fields['L'].set('0')
            root.update()
            require(not window.values and window.build['state']=='disabled', 'Принят нулевой нахлёст')
            for k,v in values.items():
                if k!='basis':
                    c.fields[k].set(str(v).replace('.',','))
            if bool(prompt.flat)!=flat:
                window.toggle.invoke()
            root.update()
            require(window.values and window.build['state']=='normal', window.status['text'])
            (window.cancel_button if cancel else window.build).invoke()
            return reply.result(timeout=2)
    return ask


def _issue(app, doc, key, parameters, status):
    req = launch(app,doc)
    result = execute(req, ask_form(key,*parameters,cancel=status=='CANCELLED'),
                     lambda *args:print(*args,flush=True))
    require(result.code==status, str(result))
    return str(req.nonce)


def _save(session, path, *, new=False):
    doc = session.document
    session.assert_current()
    if new:
        require(not doc.PathName and not path.exists(), 'Занятое имя')
        doc.SaveAs(str(path))
    else:
        require(Path(doc.PathName)==path, 'Путь изменился')
        doc.Save()
    session.assert_current()
    require(path.is_file() and Path(doc.PathName)==path and not doc.Changed, 'Сохранение модели')


def _unchanged(session, before):
    session.assert_current()
    after = workflow.inspect(session)
    require(after.record==before.record and before.roles==after.roles and before.foreign==after.foreign
            and after.element.same(after.measurement,before.measurement)
            and after.measurement.unfolded==before.measurement.unfolded,
            'Не подтверждено восстановление состояния')
    return after


def _manual(session, step):
    snap = workflow.inspect(session)
    p = snap.element.unpack(snap.record).geometry
    api = WindowsCom()
    native = api.query(session.document, 'IKompasDocument3D')
    sketch = api.query(snap.tree.roles['topSketch'],'ISketch')
    _contour(api,sketch,replace(p,H=p.H-step).contour(True),lambda:None,allow_horizontal=True)
    session.assert_current()
    require(native.RebuildDocument(), 'Ручная правка верхнего среза')
    changed = workflow.inspect(session)
    require(changed.measurement.complete and set(changed.measurement.changes)=={'H'}
            and abs(changed.measurement.H-p.H+step)<.001 and changed.record==snap.record,
            f'Ручная правка не измерена {changed.measurement}')
    return changed


def _hole(session, before):
    api = WindowsCom()
    native = api.query(session.document,'IKompasDocument3D')
    part = native.TopPart
    feature = api.query(before.tree.roles['shell'],'IFeature7')
    base = api.query(before.tree.roles['baseSketch'],'ISketch')
    ok,u,v = base.GetPointProjectionToXY(25.,0.,130.)
    require(ok, 'Проекция отверстия')
    op = api.query(part,'ISheetMetalContainer').SheetMetalHoles.Add()
    op.Name = 'Контрольное отверстие'
    op.BasePlane = part.DefaultObject(2)
    op.Body = _items(feature.ResultBodies)[0]
    op.X, op.Y, op.Diameter = u, v, 12.
    op.CutType, op.Depth = 1, 600.
    require(op.Update() and op.Valid and native.RebuildDocument(), 'Не построено отверстие')
    session.assert_current()
    current = workflow.inspect(session)
    require(current.foreign and current.foreign!=before.foreign, 'Отверстие не распознано')
    return current


def safety(app, session, target):
    before = workflow.inspect(session)
    require(not before.measurement.unfolded, 'Нужна свёрнутая деталь')
    measured = _manual(session,10.)
    with_hole = _hole(session,measured)
    data = dict(target,H=measured.measurement.H,L=target['L']+1.)
    current = workflow.edit(session,with_hole,data,False)
    require(current.foreign==with_hole.foreign and not current.tree.issues
            and current.record.features==before.record.features and not current.measurement.changes,
            'Не сохранились операции')
    session.assert_current()
    require(app.IsKompasCommandEnable(UNDO), 'Недоступна отмена')
    app.ExecuteKompasCommand(UNDO,False)
    restored = _unchanged(session,with_hole)
    require(app.IsKompasCommandEnable(UNDO+1), 'Недоступен повтор')
    app.ExecuteKompasCommand(UNDO+1,False)
    repeated = _unchanged(session,current)
    with patch('razvertka.kompas_v24.update._check_result',side_effect=RuntimeError('Контроль отката')):
        try:
            workflow.edit(session,repeated,dict(data,H=data['H']+15.),False)
        except UpdateError as exc:
            require(exc.code=='RECOVERED' and 'Контроль отката' in str(exc),str(exc))
        else:
            raise ValueError('Не сработал контрольный отказ')
    recovered = _unchanged(session,current)
    return dict(manual=measured.measurement.H, foreign=len(current.foreign),
                undo=restored.record.revision, redo=repeated.record.revision,
                recovered=recovered.record.revision)


def test_part(app, folder, element, cases):
    path = guard_path(folder,folder/'Новое сечение.m3d')
    check_session(app)
    key = element.key
    _issue(app,None,key,cases[0],'CANCELLED')
    check_session(app)
    nonce = _issue(app,None,key,cases[0],'CREATED')
    doc = app.ActiveDocument
    require(doc and app.Documents.Count==1 and not doc.PathName, 'Новая деталь')
    try:
        with connect(launch(app,doc)) as session:
            before = workflow.inspect(session)
            require(before.record.instance==nonce and before.record.element==key,'Подмена тестовой детали')
            rows = [measure(session,before)]
            _save(session,path,new=True)
    finally:
        require(doc.Reference==app.ActiveDocument.Reference and app.Documents.Count==1
                and (not doc.PathName or Path(doc.PathName)==path) and doc.Close(0),'Закрытие детали')

    for i,case in enumerate(cases[1:],2):
        with opened(app,path,discard=True) as doc:
            old = digest(path)
            _issue(app,doc,key,case,'CANCELLED')
            require(not doc.Changed and old==digest(path),'Изменения после отмены формы')
            _issue(app,doc,key,case,'UPDATED')
            require(old==digest(path),'Неожиданное сохранение')
            with connect(launch(app,doc)) as session:
                result = workflow.inspect(session)
                rows.append(measure(session,result))
                verify_rows(rows,element,cases[:i])
                _save(session,path)
    with opened(app,path,discard=True) as doc, connect(launch(app,doc)) as session:
        readback = workflow.inspect(session)
        require(readback.record==result.record and readback.measurement.complete
                and not readback.measurement.changes and not readback.tree.issues,
                'Повторное чтение детали')
        sha = digest(path)
        extra = safety(app,session,cases[-1][0])
    require(digest(path)==sha,'Пробы отмены повлияли на сохранённую деталь')
    check_session(app)
    return dict(rows=rows, extra=extra, sha256=sha)


def _run(case, element, cases):
    import pythoncom
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        app = WindowsCom().attach()
        check_session(app)
        folder = guard_path(RUNS,RUNS/(case+'-'+uuid4().hex))
        folder.mkdir()
        print(folder,flush=True)
        report = dict(before=_state())
        registry = application_catalog()
        with ExitStack() as stack:
            if element.key not in {e.key for e in registry.list_ready()}:
                registry.register(element)
                for module in ('commands','workflow','record','kompas_v24.update'):
                    stack.enter_context(patch('razvertka.'+module+'.application_catalog',return_value=registry))
            report.update(test_part(app,folder,element,cases))
        report['after'] = _state()
        require(report['before']==report['after'],'Не восстановлен сеанс КОМПАСа')
        verify_rows(report['rows'],element,cases)
        write_report(folder,report)
        print('PASS',case,report['extra'],flush=True)
        return 0
    finally:
        pythoncom.CoUninitialize()


def run(case, element, cases):
    from concurrent.futures import ThreadPoolExecutor
    import pythoncom  # Keep the caller's apartment while the worker owns its STA.
    require(case.isalnum() and len(cases)>=2,'Идентификатор и варианты испытания')
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_run,case,element,cases).result()
