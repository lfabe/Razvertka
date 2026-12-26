"""D08 operator trial. Requires explicit permission, v24, a fresh MSI profile and a local RTW."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4
from zipfile import ZipFile

from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24.session import connect
from razvertka.standalone import data_dir
from tools.package_v24 import WORK, audit_worker, payload
from .duck_acceptance import _dimensions, _files as verify_hashes, _hash, _near
from .duck_d05 import _break_edit, _files, _hashes
from .duck_inspect import _window
from .duck_live import _state
from .duck_probe import RUNS, WindowsCom, check_session, digest, guard_path, launch, require
from .duck_trial import write_report
from tests.duck_cases import nominal

VERSION = '0.12.0'
LOCAL = RUNS.parent/'bin'/'Razvertka.rtw'
DIST = RUNS.parents[2]/'dist'
STEM = f'Razvertka-v24-{VERSION}-x64'
MSI = DIST/(STEM+'.msi')


def verify_delivery(report):
    try:
        state = report['after']
        require('error' not in report and report['version']==VERSION and report['before']==state
                and state['documents']==0 and state['input'] is True and _hash(state['libraries']),
                'Не восстановлено исходное состояние КОМПАСа')
        require(report['self_test']==[0,0] and report['installed']==len(payload)
                and report['removed'] is True and _hash(report['msi']) and _hash(report['zip']),
                'Ошибка автономной поставки')
        for name in ('local','installed_rtw'):
            r = report[name]
            verify_hashes(r['before'])
            require(r['active']==['root','middle','root'] and r['paths']==[4]*4
                    and r['commands']==['CREATED','UPDATED','UPDATED','RECOVERED']
                    and (r['created'],r['seam'],r['root'],r['restored'])==(1,2,3,3)
                    and _near(r['angle'],123) and _near(r['height'],325)
                    and r['before']==r['after'], f'Ошибка D08 {name}')
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f'Не хватает данных D08 {exc}') from exc


def audit():
    import msilib
    archive = DIST/(STEM+'.zip')
    sums = {name:value for value,name in (s.split() for s in (DIST/(STEM+'.sha256')).read_text().splitlines())}
    require(sums=={p.name:digest(p) for p in (MSI,archive)}, 'SHA-256 MSI и ZIP')
    db = msilib.OpenDatabase(str(MSI), msilib.MSIDBOPEN_READONLY)
    query = db.OpenView("SELECT `Value` FROM `Property` WHERE `Property`='ProductVersion'")
    query.Execute(None)
    require(query.Fetch().GetString(1)==VERSION, 'Версия установщика')
    audit_worker(WORK/'RazvertkaWorker.exe')
    with ZipFile(archive) as z:
        require(z.testzip() is None and sorted(z.namelist())==sorted(payload)
                and all(z.read(n)==(WORK/n).read_bytes() for n in payload), 'Состав ZIP')
    return dict(version=VERSION, msi=sums[MSI.name], zip=sums[archive.name])


def self_test(folder, home):
    home.mkdir()
    windows = Path(os.environ['SystemRoot'])
    env = dict(os.environ, PATH=os.pathsep.join(map(str, (windows/'System32', windows))),
               LOCALAPPDATA=str(home), TEMP=str(home), TMP=str(home), KOMPAS_SDK='',
               PYTHONHOME=str(home/'absent'), PYTHONPATH=str(home/'absent'))
    result = subprocess.run([folder/'RazvertkaWorker.exe','--self-test'], cwd=home, env=env, timeout=90)
    require(result.returncode==0, f'Ошибка проверки в изоляции {folder}')
    return result.returncode


def location():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Razvertka\v24',
                            access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return Path(winreg.QueryValueEx(key, 'InstallLocation')[0])
    except FileNotFoundError:
        return None


def install_args(args, target):
    # Windows Installer expects quoting around the value, not the whole assignment.
    return subprocess.list2cmdline(args) + f' INSTALLDIR="{target}"'


def installer(folder, install):
    target = guard_path(folder, folder/'Поставка v24')
    if install:
        require(not target.exists() and location() is None, 'Уже установлена рабочая копия')
    else:
        require(location()==target, 'Путь тестовой установки изменился')
    mode = '/i' if install else '/x'
    log = folder/('install.log' if install else 'remove.log')
    args = [Path(os.environ['SystemRoot'])/'System32/msiexec.exe',mode,MSI,'/qn','/norestart','/L*v',log]
    if install:
        args = install_args(args, target)
    result = subprocess.run(args, timeout=180)
    require(result.returncode==0, f'Ошибка Windows Installer {result.returncode}. Журнал {log}')
    require(location()==(target if install else None), 'Регистрация установщика')
    return target


def _find(libs, path):
    return next((item for item in (libs.Item(i) for i in range(libs.Count))
                 if Path(item.PathName)==path), None)


@contextmanager
def connected(app, path):
    libs = app.LibraryManager.ProceduresLibraries
    local = _find(libs, LOCAL)
    require(local is not None, 'Сначала добавьте локальную RTW в менеджер библиотек')
    group, attached, auto = local.LibraryManagerFolder, local.Attach, local.AutoStartStatus
    try:
        if path!=LOCAL:
            require(_find(libs,path) is None, 'Путь испытания уже подключён')
            local.Attach = False
            local.Delete()
            require(_find(libs,LOCAL) is None, 'Локальная запись осталась в менеджере')
            libs.Add(str(path), group)
        lib = _find(libs, path)
        require(lib is not None, 'Не зарегистрирована тестовая библиотека')
        lib.Attach = True
        require(lib.Attach and Path(lib.PathName)==path, 'Не загружена библиотека D08')
        yield lib
    finally:
        if path!=LOCAL:
            test = _find(libs, path)
            if test is not None:
                test.Attach = False
                test.Delete()
            if _find(libs, LOCAL) is None:
                libs.Add(str(LOCAL), group)
        original = _find(libs, LOCAL)
        original.Attach = attached
        if original.AutoStartStatus!=auto:
            original.AutoStartStatus = auto
        require(original.Attach==attached and original.AutoStartStatus==auto
                and original.LibraryManagerFolder==group, 'Исходная библиотека не восстановлена')


def _observe(logs, prior, mode):
    end = time.monotonic()+300
    while time.monotonic()<end:
        time.sleep(.25)
        for path in set(logs.glob('*.jsonl'))-prior:
            lines = path.read_text('utf-8')
            if not lines.endswith('\n'):
                continue
            data = [json.loads(line) for line in lines.splitlines()]
            if data[-1]['status'] not in ('START','CONNECTED'):
                require(data[0]['status']=='START' and all(x['nonce']==path.stem and x['mode']==mode
                        for x in data), 'Чужой журнал команды')
                return data[-1]
    raise TimeoutError('Нет результата команды D08')


def _command(app, lib, files, role, expected, driver):
    check_session(app)
    mode = 'edit' if role else 'create'
    if role:
        doc = app.Documents.Open(str(files[role]), True, False)
        require(doc and Path(doc.PathName)==files[role] and not doc.Changed
                and doc.Reference==app.ActiveDocument.Reference, 'Не подтверждено окно D08')
    logs = RUNS if Path(lib.PathName)==LOCAL else data_dir()/'logs'
    prior = set(logs.glob('*.jsonl'))
    print(expected, role or 'new', files['root'].parent.parent, flush=True)
    require(lib.Execute(2 if role else 1, None, False), 'Отказ Execute')
    if driver:
        driver(app, lib, files, role, expected, logs, prior)
    entry = _observe(logs, prior, mode)
    require(entry['status']==expected, str(entry))
    count = sum(str(p) in entry['detail'].splitlines() for p in files.values())
    require(count==len(files) and (not role or '.backup-' in entry['detail']), 'Пути в журнале')
    active = next(r for r,p in files.items() if p==Path(app.ActiveDocument.PathName))
    while app.Documents.Count:
        doc = app.ActiveDocument
        require(doc and Path(doc.PathName) in files.values() and not doc.Changed and doc.Close(0),
                'Посторонняя или изменённая вкладка')
    require(not pending(files['root'].parent) and app.EnableTaskAccess, 'Остался журнал или занят ввод')
    return entry['status'], count, active


def _read(app, files, inputs):
    with connect(launch(app)), _window(app, files, 'root') as backend:
        snap = capture(backend, Duck())
        require(not snap.changes and not snap.conflicts and not snap.movements, 'Ошибка чтения D08')
        _dimensions(snap.actual, inputs, 'D08')
        return snap


def trial(app, folder, library, driver):
    folder.mkdir()
    files = _files(folder/'Утка')
    data = dict(commands=[], paths=[], active=[])
    inputs = nominal()
    with connected(app, library) as lib:
        for step, role, change in [('created',None,{}), ('seam','middle',dict(B2=123.)),
                                   ('root','root',dict(H=325.)), ('restored','right',{})]:
            if step=='restored':
                data['before'] = _hashes(files)
                with connect(launch(app)):
                    _break_edit(app, files, 'middle')
                require(pending(files['root'].parent) and _hashes(files)!=data['before'],
                        'Не достигнуто прерывание записи')
            inputs.update(change)
            expected = 'CREATED' if not role else 'RECOVERED' if step=='restored' else 'UPDATED'
            status,count,active = _command(app, lib, files, role, expected, driver)
            data['commands'].append(status)
            data['paths'].append(count)
            if step!='restored':
                data['active'].append(active)
            snap = _read(app, files, inputs)
            data[step] = snap.root.revision
            if step=='created':
                identity = snap.root.instance
            require(identity==snap.root.instance, 'Сменился экземпляр')
            print(status, step, snap.root.revision, dict(snap.actual), flush=True)
        data.update(after=_hashes(files), angle=snap.actual['B2'], height=snap.actual['H'])
    return data


def _run(folder, driver):
    import pythoncom
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        app = WindowsCom().attach()
        report = dict(audit(), before=_state())
        require(location() is None, 'Не заменяйте уже установленную рабочую копию')
        report['self_test'] = [self_test(WORK,folder/'До установки')]
        report['local'] = trial(app, folder/'local', LOCAL, driver)
        require(_state()==report['before'], 'Состояние после локальной RTW')
        target = installer(folder, True)
        try:
            names = sorted(p.name for p in target.iterdir())
            require(names==sorted(payload) and all(digest(target/n)==digest(WORK/n) for n in names),
                    'Установленные файлы отличаются от сборки')
            report['installed'] = len(names)
            report['self_test'].append(self_test(target, folder/'После установки'))
            report['installed_rtw'] = trial(app, folder/'installed', target/LOCAL.name, driver)
        finally:
            require(_find(app.LibraryManager.ProceduresLibraries, target/LOCAL.name) is None,
                    'Тестовая RTW ещё подключена')
            installer(folder, False)
        report.update(removed=not any((target/n).exists() for n in payload), after=_state())
        verify_delivery(report)
        write_report(folder, report)
        print('PASS D08', folder, flush=True)
        return 0
    finally:
        pythoncom.CoUninitialize()


def run(driver=None):
    from concurrent.futures import ThreadPoolExecutor
    import pythoncom  # Initialize the main thread before the worker takes its own STA.
    folder = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
    folder.mkdir()
    print(folder, flush=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_run, folder, driver).result()
