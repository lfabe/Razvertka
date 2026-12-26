"""D07 compatibility with the released worker and previously saved standalone parts."""
import os
from pathlib import Path
import subprocess
import time
import json
from zipfile import ZipFile

import ruled_lap_v24 as cad
from razvertka import workflow
from razvertka.commands import execute
from razvertka.kompas_v24.session import connect
from .duck_acceptance import LEGACY, PACKAGE_SHA256
from .duck_forms import opened, part_form, registry
from .duck_probe import RUNS, check_session, digest, guard_path, launch, require


ARCHIVE = RUNS.parents[2]/'dist'/'Razvertka-v24-0.11.0-x64.zip'


def preflight():
    import psutil
    require(psutil.Process().is_running(), 'Недоступен контроль процесса помощника')
    require(digest(ARCHIVE)==PACKAGE_SHA256, 'Не подтверждена поставка 0.11.0')
    for key in LEGACY:
        guard_path(RUNS, _archive(key))


def _copy(source, dest):
    original = digest(guard_path(RUNS, source))
    with guard_path(RUNS, dest).open('xb') as stream:
        stream.write(source.read_bytes())
    require(original==digest(dest), 'Контрольная сумма копии')
    return original


def _dismiss(proc):
    import psutil
    import win32con
    import win32gui
    import win32process

    pids = {proc.pid, *(p.pid for p in psutil.Process(proc.pid).children(recursive=True))}
    def close(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] in pids and win32gui.IsWindowVisible(hwnd)
                and win32gui.GetWindowText(hwnd)=='Развёртки с нахлёстом · Изменить'):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return True
    win32gui.EnumWindows(close, None)


def _worker(exe, request):
    args = [exe, request.mode, str(request.pid), str(request.main_hwnd), str(request.frame_hwnd),
            str(request.nonce), str(request.reference)]
    log = exe.parent/'Razvertka'/'v24'/'logs'/f'{request.nonce}.jsonl'
    proc = subprocess.Popen(args, env=dict(os.environ, LOCALAPPDATA=str(exe.parent)), cwd=exe.parent)
    end = time.monotonic()+90
    while proc.poll() is None and time.monotonic()<end:
        time.sleep(.3)
        if log.is_file() and 'INVALID_RECORD' in log.read_text('utf-8'):
            if proc.poll() is None:
                _dismiss(proc)
    if proc.poll() is None:
        _dismiss(proc)
    rc = proc.wait(timeout=10)
    entries = [json.loads(s) for s in log.read_text('utf-8').splitlines()]
    require(rc==1 and [e['status'] for e in entries]==['START','CONNECTED','INVALID_RECORD']
            and all(e['nonce']==str(request.nonce) for e in entries), f'0.11.0 {rc} {entries}')
    return entries[-1]


def old(app, folder, source):
    folder.mkdir()
    checksum = digest(ARCHIVE)
    require(checksum==PACKAGE_SHA256, 'Не подтверждена поставка 0.11.0')
    exe = folder/'RazvertkaWorker.exe'
    with ZipFile(ARCHIVE) as archive, exe.open('xb') as stream:
        stream.write(archive.read(exe.name))
    path = folder/source.name
    before = _copy(source, path)
    with opened(app, path) as doc:
        require(not doc.Changed, 'Изменённая копия')
        result = _worker(exe, launch(app, doc))
        require(app.Documents.Count==1 and app.ActiveDocument.Reference==doc.Reference,
                'Изменился документ старого помощника')
    require(digest(source)==before, 'Изменён исходный образец')
    return dict(version=ARCHIVE.name.split('-')[2], code=result['status'], detail=result['detail'],
                before=before, after=digest(path), package=checksum)


def _archive(key):
    group, index = key.split('.')
    n = int(index)
    if group=='cylinder':
        prefix = 'CYL' if n==1 else f'C{n}'
        pattern = f'{prefix}-????????/cylinder.m3d'
    elif n==1:
        pattern = 'C1-????????/Cone211-*/smooth.m3d'
    elif n==2:
        pattern = 'V08-*/trial.m3d'
    else:
        pattern = f'K{n}-????????/cone-{index}.m3d'
    source = max(RUNS.glob(pattern), key=lambda p:p.stat().st_mtime, default=None)
    require(source, f'Нет старого образца {key} по шаблону {pattern}')
    return source


def _solid(api, doc):
    top = api.query(doc, 'IKompasDocument3D').TopPart
    faces = cad.model_objects(api, api.query(top, 'IFeature7'), 6, 'IFace')
    body = api.query(faces[0].Body, 'IBody7')
    return bool(body.IsSolid and all(api.query(f.Body, 'IBody7').Reference==body.Reference for f in faces))


def standalone(app, folder, key, source=None):
    check_session(app)
    folder.mkdir()
    api = cad.WindowsCom()
    catalog = registry()
    element = catalog.get(key)
    path = folder/'new.m3d'
    def ask(kind, payload):
        require(kind=='form', f'Неожиданный вопрос {kind}')
        return part_form(payload, key)

    create = launch(app)
    result = execute(create, ask, lambda *args: None, catalog=catalog)
    require(result.code=='CREATED', str(result))
    doc = app.ActiveDocument
    edit = launch(app, doc)
    with connect(edit) as session:
        created = workflow.inspect(session, catalog=catalog)
        require(created.record.instance==str(create.nonce) and created.record.element==key
                and not doc.PathName, 'Чужой экземпляр')
    result = execute(edit, ask, lambda *args: None, catalog=catalog)
    with connect(launch(app, doc)) as session:
        try:
            require(result.code=='UPDATED', str(result))
            edited = workflow.inspect(session, catalog=catalog)
            require(edited.record.instance==created.record.instance
                    and edited.record.features==created.record.features, 'Изменились связи')
            flat = edited.measurement.unfolded
            if key!='cone.01':
                top = api.query(doc, 'IKompasDocument3D').TopPart
                unfold = api.query(top, 'ISheetMetalContainer').SheetMetalBendUnfoldParameters
                require(flat and unfold.Unfold, 'Не показана развёртка')
                session.assert_current()
                unfold.Unfold = False
                require(not unfold.Unfold, 'Деталь не свернулась')
            session.assert_current()
            require(not doc.PathName and not path.exists(), 'Занятое имя')
            doc.SaveAs(str(path))
            require(Path(doc.PathName)==path and path.is_file() and not doc.Changed, 'Ошибка сохранения')
        finally:
            session.assert_current()
            require(doc.Reference==session.document.Reference and (not doc.PathName or Path(doc.PathName)==path)
                    and doc.Close(0), 'Не удалось закрыть тестовую заготовку')
    with opened(app, path) as doc, connect(launch(app, doc)) as session:
        new = workflow.inspect(session, catalog=catalog)
        require(new.record==edited.record and new.measurement.complete and not new.measurement.changes
                and not new.measurement.unfolded, 'Повторное открытие одиночной детали')
        row = dict(key=new.record.element, created=created.record.revision, edited=edited.record.revision,
                   reopened=new.record.revision, solid=_solid(api, doc), flat=flat,
                   before=element.form(created.measurement).inputs['L'],
                   after=element.form(new.measurement).inputs['L'])
    copy = folder/'old.m3d'
    if source is None:
        source = _archive(key)
    before = _copy(source, copy)
    with opened(app, copy) as doc, connect(launch(app, doc)) as session:
        prior = workflow.inspect(session, catalog=catalog)
        require(prior.measurement.complete, 'Неполные размеры старой детали')
    require(digest(source)==before, 'Изменился старый образец')
    return dict(row, old_key=prior.record.element, old_hash=before, copy_hash=digest(copy))
