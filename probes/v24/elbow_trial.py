"""Opt-in KOMPAS-3D v24 acceptance for 271. New test documents only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.commands import execute
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.composite.recovery import resume
from razvertka.elements.elbow_01.adapter import Elbow
from razvertka.elements.elbow_01.geometry import roles, seams, titles
from razvertka.kompas_v24 import assembly
from tests.elbow_cases import nominal
from .duck_acceptance import LEGACY, _dimensions, _files as verify_hashes, _near
from .duck_d05 import Interrupt, _hashes
from .duck_forms import _cycles, _page
from .duck_inspect import _window
from .duck_live import _state
from .duck_probe import RUNS, WindowsCom, check_session, guard_path, launch, require
from .duck_trial import write_report


def registry():
    catalog = application_catalog()
    if not any(e.key == Elbow.key for e in catalog.list_ready()):
        catalog.register_composite(Elbow())
    return catalog


def paths(folder, count, name):
    return {'root': folder/(name+'.a3d'), **{
        role: folder/f'{name} — {label}.m3d' for role,label in titles(count).items()}}


def verify_row(row, expected, revision, active, local):
    order = roles(expected['m'])
    n = len(order)
    _dimensions(row['actual'], expected, '271')
    verify_hashes(row['hashes'], ('root', *order))
    require(row['active'] == active and row['local'] == local and row['revision'] == revision
            and row['code'] == ('CREATED' if revision==1 else 'UPDATED'), 'Окно и ревизии 271')
    for key, count in (('instances',n+1), ('occurrences',n)):
        require(len(row[key]) == len(set(row[key])) == count and all(row[key]), 'Повтор идентификатора')
    require(len(row['cycles']) == len(row['contacts']) == n
            and all(len(c) == 2 and all(_near(v, expected['s']) for v in c) for c in row['cycles'])
            and all(_near(v, expected['L']) for v in row['contacts']), 'Развёртки или нахлёст')
    require(len(row['errors']) == n-1 and all(_near(e, 0.) for e in row['errors']), 'Стыки')


def _form(prompt, changes, origin, cancel):
    with _page(prompt, Elbow.key) as (window, reply):
        c, root = window.controls, window.root
        require(not window.toggle.winfo_ismapped(), 'У сборки нет общей развёртки.')
        if not origin:
            c.fields['m'].set('0')
            root.update()
            require(window.values is None and window.build['state']=='disabled', 'Разрешено m=0')
            c.fields['m'].set(str(changes['m']))
            root.update()
            require(len(c.variables)==changes['m']+2, 'Число углов')
        else:
            require(c.entries['m'].instate(['readonly']), 'Число секторов не закреплено.')
            if origin != 'root':
                key = seams(c.count)[origin]
                require(c.active == origin and c.selector.instate(['disabled'])
                        and all(e.instate(['readonly']) for e in c.entries.values())
                        and set(window.values) == {key}, 'Неверная область редактирования звена.')
        if 'basis' in changes:
            c.basis.set(changes['basis'])
        for key, value in changes.items():
            if key in ('basis','m'):
                continue
            if key.startswith('B') and origin in (None, 'root'):
                c.selector.current(int(key[1:])-1)
                c.selector.event_generate('<<ComboboxSelected>>')
                root.update()
                require(str(c.seam.cget('textvariable')) == str(c.fields[key]), 'Угол соседнего звена')
            c.fields[key].set(str(value).replace('.', ','))
        root.update()
        require(window.values is not None, window.status['text'])
        if cancel:
            window.cancel_button.invoke()
        else:
            window.build.invoke()
        return reply.result(timeout=1)


def command(app, parent, files, origin, changes, *, cancel=False):
    check_session(app)
    doc = app.Documents.Open(str(files[origin]), True, False) if origin else None
    def ask(kind, payload):
        if kind == 'form':
            return _form(payload, changes, origin, cancel)
        if kind == 'destination' and not origin:
            return parent, files['root'].stem
        if kind == 'confirm' and not cancel:
            require(all(str(p) in payload.splitlines() for p in files.values())
                    and (not origin or '.backup-' in payload), 'Не подтверждены пути 271')
            return True
        raise ValueError(f'Неожиданный запрос {kind} {payload}')

    try:
        if origin:
            require(Path(doc.PathName) == files[origin], 'Другая вкладка.')
        result = execute(launch(app, doc), ask, lambda *args: None, catalog=registry())
        print(origin or 'new', result.code, result.message[:160], flush=True)
        require(result.code == ('CANCELLED' if cancel else 'UPDATED' if origin else 'CREATED'),
                str(result))
        if cancel:
            return
        require(set(result.paths) == set(files.values()), 'Не все пути в результате')
        active = next(k for k, path in files.items() if path == Path(app.ActiveDocument.PathName))
        return dict(code=result.code, active=active)
    finally:
        while app.Documents.Count:
            current = app.ActiveDocument
            require(current and Path(current.PathName) in files.values()
                    and not current.Changed and current.Close(0), 'Не подтверждено тестовое окно.')


def read_kit(app, files, row, element):
    hashes = _hashes(files)
    with _window(app, files, 'root') as b:
        snap = capture(b, element)
        require(not snap.changes and not snap.conflicts and not snap.movements, 'Ошибка перечитывания сборки')
        layout = element.plan_change(dict(snap.root.inputs), snap.measurements)
        order = tuple(m.role for m in layout.members)
        errors = []
        separation = assembly._separation
        def record(first, second):
            errors.append(separation(first, second))
            return errors[-1]
        with b.inspecting(), patch.object(assembly, '_separation', record):
            warnings = b.verify_joints(layout)
        row.update(actual=dict(snap.actual), revision=snap.root.revision, hashes=hashes,
                   local=[snap.children[r].record.revision for r in order],
                   occurrences=[link.occurrence for link in snap.root.links],
                   instances=[snap.root.instance, *(snap.children[r].record.instance for r in order)],
                   operations={r:snap.children[r].record.features for r in order},
                   errors=errors, warnings=list(warnings), contacts=[snap.measurements[r].L for r in order])
    print('measured', dict(snap.actual), row['local'], row['errors'], flush=True)
    return layout,snap


def measure(app, files, row):
    layout,snap = read_kit(app,files,row,Elbow())
    row['cycles'] = [_cycles(app, files[m.role], m, snap.measurements[m.role]) for m in layout.members]
    require(_hashes(files) == row['hashes'], 'Разгибание изменило файлы.')
    return row


def _restart(app, files, count, element=None):
    element = element or Elbow()
    original = _hashes(files)
    folder = files['root'].parent
    with _window(app, files, 'root') as b:
        before = capture(b, element)
        old = b.retire
        def interrupt(role, value):
            old(role, value)
            if role == 'sector02':
                raise Interrupt()
        with patch.object(b, 'retire', interrupt):
            try:
                edit(b, before, dict(before.actual, R=before.actual['R']+15.))
            except Interrupt:
                pass
            else:
                raise ValueError('Не достигнуто прерывание между секторами.')
    j = pending(folder)
    require(j and set(j.saved_hashes) == {'inlet','sector01','sector02'} and _hashes(files)!=original,
            'Неверная фаза прерывания.')
    with _window(app, files, 'outlet') as b:
        out = resume(b, folder, lambda msg: str(j.backup) in msg)
        require(out.code == 'RECOVERED' and _hashes(files)==original and not pending(folder)
                and len(original)==count+3, f'Ошибка восстановления {out}')
        restored = capture(b, element)
        require(restored.serializable()==before.serializable(), 'Изменились связи или геометрия отвода.')
        print('restored', out.revision, flush=True)
    return original


def sample(app, folder, initial, edit_kit):
    print('sample', folder, initial, flush=True)
    folder.mkdir()
    count = initial['m']
    name = 'Отвод 271'
    files = paths(guard_path(folder, folder/name), count, name)
    row = measure(app, files, command(app, folder, files, None, initial))
    verify_row(row, initial, 1, 'root', [1]*(count+2))
    result = {'created': row}
    if edit_kit:
        values = dict(initial)
        command(app, folder, files, 'outlet', {'B4':315.}, cancel=True)
        require(row['hashes'] == _hashes(files), 'Отмена изменила документы.')
        for key, revision, role, changes, local in (
                ('seam',2,'sector02',dict(B3=143.),[1,1,2,1]),
                ('root',3,'root',dict(A=75.,R=350.,L1=120.,L2=215.),[2,2,3,2])):
            values.update(changes)
            updated = measure(app, files, command(app, folder, files, role, changes))
            verify_row(updated, values, revision, role, local)
            require(all(updated[k]==row[k] for k in ('instances','occurrences','operations')),
                    'Изменились связи звеньев или операции.')
            result[key] = updated
        result['restored'] = _restart(app, files, count)
    return result


def regression(app, folder):
    from .duck_forms import command as duck_command, measure as duck_measure
    from .duck_d05 import _files
    from .duck_legacy import standalone
    folder.mkdir()
    files = _files(folder/'Утка')
    duck_command(app, folder, None, {})
    row = duck_measure(app, files, duck_command(app, folder, 'middle', {'B2':127.}))
    require(row['local']==[1,2,1] and row['revision']==2 and _near(row['actual']['B2'],127.)
            and len(row['errors'])==2 and all(_near(v,0.) for v in row['errors']), 'Регрессия «Утки»')
    legacy = {}
    for key in LEGACY:
        entry = standalone(app, folder/key, key)
        require(entry['key']==entry['old_key']==key and entry['old_hash']==entry['copy_hash']
                and entry['solid'] and entry['flat']==(key!='cone.01') and _near(entry['after'],7.),
                f'Регрессия {key}')
        legacy[key] = entry
        print('PASS', key, flush=True)
    return dict(duck=row, legacy=legacy)


def _run(case):
    import pythoncom
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        app = WindowsCom().attach()
        folder = guard_path(RUNS, RUNS/('D271-'+uuid4().hex))
        folder.mkdir()
        print(folder, flush=True)
        report = dict(before=_state())
        if case == 'nominal':
            report[case] = sample(app, folder/case, nominal(), True)
        elif case == 'inner':
            report[case] = sample(app, folder/case, nominal(1, A=60., R=215., D=196., basis='inner',
                                  B1=0., B2=133., B3=359.9, L1=0.), False)
        elif case == 'regression':
            report[case] = regression(app, folder/case)
        else:
            raise ValueError(case)
        report.update(after=_state())
        require(report['before']==report['after'], 'Не восстановлен сеанс.')
        write_report(folder, report)
        print('PASS 271',case,folder,flush=True)
        return 0
    finally:
        pythoncom.CoUninitialize()


def run(case):
    import pythoncom
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_run, case).result()


if __name__ == '__main__':
    sys.exit(run(*sys.argv[1:]))
