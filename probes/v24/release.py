"""Shared Windows Installer and RTW acceptance checks. Requires explicit permission, v24, a fresh MSI profile and a local RTW."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4
from zipfile import ZipFile

from razvertka.composite.journal import pending
from razvertka.standalone import data_dir
from tools.package_v24 import WORK, audit_worker, payload, version_tuple
from .duck_acceptance import _hash
from .duck_live import _state
from .duck_probe import RUNS, WindowsCom, check_session, digest, guard_path, require
from .duck_trial import write_report

LOCAL = RUNS.parent/'bin'/'Razvertka.rtw'
DIST = RUNS.parents[2]/'dist'


def verify_package(report, version):
    state = report['after']
    require('error' not in report and report['version']==version and report['before']==state
            and state['documents']==0 and state['input'] is True and _hash(state['libraries']),
            'Не восстановлено исходное состояние КОМПАСа')
    require(report['self_test']==[0,0] and report['installed']==len(payload)
            and report['removed'] is True and _hash(report['msi']) and _hash(report['zip']),
            'Ошибка автономной поставки')


def package_stem(version):
    version_tuple(version)
    return f'Razvertka-v24-{version}-x64'


def audit(version):
    import msilib
    stem = package_stem(version)
    msi = DIST/(stem+'.msi')
    archive = DIST/(stem+'.zip')
    sums = {name:value for value,name in (s.split() for s in (DIST/(stem+'.sha256')).read_text().splitlines())}
    require(sums=={p.name:digest(p) for p in (msi,archive)}, 'SHA-256 MSI и ZIP')
    db = msilib.OpenDatabase(str(msi), msilib.MSIDBOPEN_READONLY)
    query = db.OpenView("SELECT `Value` FROM `Property` WHERE `Property`='ProductVersion'")
    query.Execute(None)
    require(query.Fetch().GetString(1)==version, 'Версия установщика')
    audit_worker(WORK/'RazvertkaWorker.exe')
    with ZipFile(archive) as z:
        require(z.testzip() is None and sorted(z.namelist())==sorted(payload)
                and all(z.read(n)==(WORK/n).read_bytes() for n in payload), 'Состав ZIP')
    return dict(version=version, msi=sums[msi.name], zip=sums[archive.name])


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


def installer(folder, install, version):
    msi = DIST/(package_stem(version)+'.msi')
    target = guard_path(folder, folder/'Поставка v24')
    if install:
        require(not target.exists() and location() is None, 'Уже установлена рабочая копия')
    else:
        require(location()==target, 'Путь тестовой установки изменился')
    mode = '/i' if install else '/x'
    log = folder/('install.log' if install else 'remove.log')
    args = [Path(os.environ['SystemRoot'])/'System32/msiexec.exe',mode,msi,'/qn','/norestart','/L*v',log]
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
        require(lib.Attach and Path(lib.PathName)==path, 'Не загружена библиотека')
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
    raise TimeoutError('Нет результата команды')


def command(app, lib, files, role, expected, driver):
    check_session(app)
    mode = 'edit' if role else 'create'
    if role:
        doc = app.Documents.Open(str(files[role]), True, False)
        require(doc and Path(doc.PathName)==files[role] and not doc.Changed
                and doc.Reference==app.ActiveDocument.Reference, 'Не подтверждено окно')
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


def _run(folder, version, case, trial, verify, driver, local):
    import pythoncom
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        app = WindowsCom().attach()
        report = dict(audit(version), before=_state())
        require(location() is None, 'Не заменяйте уже установленную рабочую копию')
        report['self_test'] = [self_test(WORK,folder/'До установки')]
        if local:
            report['local'] = trial(app, folder/'local', LOCAL, driver)
            require(_state()==report['before'], 'Состояние после локальной RTW')
        target = installer(folder, True, version)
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
            installer(folder, False, version)
        report.update(removed=not any((target/n).exists() for n in payload), after=_state())
        verify(report)
        write_report(folder, report)
        print('PASS', case, folder, flush=True)
        return 0
    finally:
        pythoncom.CoUninitialize()


def run_release(version, case, trial, verify, driver=None, *, local=False):
    from concurrent.futures import ThreadPoolExecutor
    import pythoncom  # Initialize the main thread before the worker takes its own STA.
    require(case.isalnum(), 'Неверная метка проверки')
    folder = guard_path(RUNS, RUNS/(case+'-'+uuid4().hex))
    folder.mkdir()
    print(folder, flush=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_run, folder, version, case, trial, verify, driver, local).result()
