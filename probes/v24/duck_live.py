"""Opt-in D07. Run against empty KOMPAS v24 only. Each subtrial owns its COM session."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from ruled_lap_v24 import WindowsCom
from .duck_probe import RUNS, check_session, guard_path, require
from .duck_acceptance import CASES, LEGACY, _prior, verify_acceptance
from .duck_trial import write_report


def _state():
    app = WindowsCom().attach()
    check_session(app)
    libs = app.LibraryManager.ProceduresLibraries
    items = [libs.Item(i) for i in range(libs.Count)]
    links = sorted((item.PathName, item.Attach) for item in items)
    require(links and app.EnableTaskAccess, 'Нет библиотек или доступ к вводу занят')
    print('v24', app.GetSystemVersion(), 'libraries', len(links), 'attached', sum(x[1] for x in links))
    return dict(input=app.EnableTaskAccess, documents=app.Documents.Count,
                libraries=hashlib.sha256(json.dumps(links).encode()).hexdigest())


def _save(folder, name, data):
    with guard_path(folder, folder/name).open('x', encoding='utf-8') as out:
        json.dump(data, out, ensure_ascii=False, indent=2, allow_nan=False)


def _load(path):
    return json.loads(guard_path(RUNS, path).read_text('utf-8'))


def _repeat(stage):
    # A fresh process is required after D05 releases the original COM client.
    proc = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', '-u', '-m',
                             'probes.v24.duck_trial', stage], stdout=subprocess.PIPE,
                            text=True, encoding='utf-8')
    with proc:
        folder = None
        passed = False
        for line in proc.stdout:
            line = line.strip()
            if 'Развёртка проверена' not in line:
                print(stage, line[:160], flush=True)
            if line.startswith(str(RUNS)) and re.fullmatch('D222-[a-f0-9]{32}', Path(line).name):
                folder = guard_path(RUNS, Path(line))
            if line == 'PASS '+stage:
                passed = True
        require(proc.wait()==0 and folder and passed, f'Не завершён {stage}')
    return folder


def _history():
    # D01 and D02 are the signed-off design experiments, not fresh production trials.
    history = {}
    for path in sorted(RUNS.glob('D222-*/report.json'), key=lambda p:p.stat().st_mtime):
        row = _load(path)
        if 'error' in row:
            continue
        if 'restore_verified' in row and row['restore_verified']:
            history['D01'] = path.parent.name
        if 'equal' in row and row['equal'].get('swapped') is True:
            history['D02'] = path.parent.name
    require(len(history)==2, 'Не найдены подтверждённые эксперименты D01 и D02')
    return history


def repeat():
    from .duck_legacy import preflight
    preflight()
    before = _state()
    history = _history()
    folder = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
    folder.mkdir()
    print('D07 folder', folder, flush=True)
    _save(folder, 'before.json', before)
    for stage in ('D03','D04','D05','D06'):
        history[stage] = _repeat(stage).name
        _save(folder, stage+'.json', history)
    evidence = {k:_load(RUNS/name/'report.json') for k,name in history.items()}
    _prior(evidence)
    require(_state()==before, 'После D03–D06 изменился сеанс')
    _save(folder, 'history.json', history)
    return folder


def _trial(app, folder, name, action):
    # Each retry gets new documents. Reuse completed rows only within this D07 run.
    path = folder/(name+'.json')
    if not path.exists():
        work = guard_path(folder, folder/(name+'-'+uuid4().hex[:8]))
        print('D07', work, flush=True)
        check_session(app)
        row = action(work)
        check_session(app)
        _save(folder, path.name, dict(work=work.name, data=row))
    saved = _load(path)
    work = guard_path(folder, folder/saved['work'])
    require(work.parent==folder and work.is_dir() and work.name.startswith(name+'-'),
            'Не подтверждён каталог пробы')
    return work, saved['data']


def finish(folder):
    # On pywin32's main thread a command's CoUninitialize can detach the
    # observer as well. Own a separate STA for the duration of the measurements.
    import pythoncom
    def observe():
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        try:
            return _measure(folder)
        finally:
            pythoncom.CoUninitialize()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(observe).result()


def _measure(folder):
    from .duck_forms import sample
    from .duck_d05 import _files, _hashes
    from .duck_legacy import old, standalone
    require(folder.parent==RUNS and re.fullmatch('D222-[a-f0-9]{32}', folder.name)
            and not (folder/'report.json').exists(), 'Нужен незавершённый прогон D07')
    before = _load(folder/'before.json')
    history = _load(folder/'history.json')
    report = {k:_load(RUNS/history[k]/'report.json') for k in ('D01','D02','D03','D04','D05','D06')}
    _prior(report)
    require(_state()==before, 'Перед D07 изменился сеанс')
    app = WindowsCom().attach()
    require(list(app.GetSystemVersion()[1:])==report['D01']['version'], 'Другая версия КОМПАСа')
    kits = {}
    for name in CASES:
        work, rows = _trial(app, folder, name, lambda p: sample(app, p, name))
        files = _files(work/'Утка')
        for path in files.values():
            guard_path(work, path)
        require(_hashes(files)==rows['right' if name=='nominal' else name]['hashes'],
                'Комплект изменился после измерения')
        kits.update(rows)
        if name=='nominal':
            _, kits['old'] = _trial(app, folder, 'old', lambda p: old(app, p, files['left']))
    legacy = {}
    for key in LEGACY:
        _, legacy[key] = _trial(app, folder, key, lambda p: standalone(app, p, key))
        print(key, legacy[key]['after'], legacy[key]['solid'], legacy[key]['flat'], flush=True)
    report.update(D07=kits, legacy11=legacy, restored_connections=dict(before=before, after=_state()))
    verify_acceptance(report)
    write_report(folder, report)
    print('PASS D07', folder, flush=True)
    return 0


def run():
    return finish(repeat())
