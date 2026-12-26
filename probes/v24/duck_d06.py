"""D06. Corrupt only the plug-in ID in newly created disposable v24 kits."""
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.records import dump
from razvertka.composite.repair import inspect_break, repair
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24 import storage
from razvertka.kompas_v24.kit_storage import read_envelope
from razvertka.kompas_v24.session import connect
from ruled_lap_v24 import WindowsCom
from tests.duck_cases import nominal
from .duck_d03 import _create
from .duck_inspect import _window
from .duck_probe import RUNS, check_session, digest, guard_path, launch, require
from .duck_trial import write_report


def _hashes(files):
    return {r:digest(p) for r,p in files.items()}


def _damage(app, files, kind):
    original = {}
    for role in ('left', 'middle', 'right', 'root'):
        with _window(app, files, role) as b:
            h = b.session.bind(role, app.ActiveDocument, files[role])
            with b.session.exclusive(files[role].parent):
                doc = h.document
                old = original[role] = read_envelope(doc)
                value = replace(old, revision=2)
                if role == 'root' and kind != 'operation':
                    left, *others = old.links
                    change = dict(file='прежнее.m3d') if kind == 'file' else dict(occurrence='D06-lost')
                    value = replace(value, links=(replace(left, **change), *others))
                if role == 'left' and kind == 'operation':
                    record = replace(old.record, features=dict(old.record.features, slopeCut='D06-lost'))
                    value = replace(value, record=record)
                # Bypass the normal writer, which rejects a deliberately unresolved ID.
                with h.borrow_input():
                    top, _ = storage._model_context(doc)
                    require(storage._revision_variable(top) is None, 'Ожидался новый комплект')
                    storage._advance(top, None, 2, dump(value))
                    h.assert_current()
                    doc.Save()
                    require(not doc.Changed and read_envelope(doc) == value, 'Не создана поломка')
                    b.session._records[role] = value
    return original


def _select(b, role, key):
    h = b.session.activate(role)
    api = WindowsCom()
    top, ids = storage._model_context(h.document)
    obj = ids.FindObjectById(key, top)
    manager = api.query(h.document, 'IKompasDocument3D').SelectionManager
    manager.UnselectAll()
    require(obj is not None and manager.Select(obj), 'Не выделен объект ' + key)
    h.assert_current()


def _case(app, files, original, kind, run):
    origin = 'left' if kind == 'operation' else 'root'
    initial = _hashes(files)
    folder = files['root'].parent
    report = dict(before=initial, rejected=[])
    with _window(app, files, origin) as b:
        missing = inspect_break(b)
        print('diagnosed', missing.kind, missing.role)
        require(missing.kind == kind and missing.role == 'left', 'Не та поломка')
        if kind == 'operation':
            good = original['left'].record.features['slopeCut']
            bad = [original['left'].record.features['profile']]
        elif kind == 'occurrence':
            good = original['root'].links[0].occurrence
            bad = [original['root'].links[2].occurrence]
        else:
            good = files['left']
            copy = guard_path(run, run/good.name)
            with copy.open('xb') as out:
                out.write(good.read_bytes())
            bad = [files['right'], copy, folder/'нет.m3d']
        for key in bad:
            if kind != 'file':
                _select(b, origin, key)
            try:
                repair(b, missing, key, lambda _: True)
            except KitError as e:
                print('rejected', e.code, str(e))
                report['rejected'].append(e.code)
            else:
                raise ValueError('Принят посторонний кандидат')
        if kind != 'file':
            _select(b, origin, good)
        cancelled = repair(b, missing, good, lambda _: False)
        require(cancelled.code == 'CANCELLED' and _hashes(files) == initial
                and pending(folder) is None and not list(folder.parent.glob('*.backup-*')),
                'До согласия были изменения')
        report['cancelled'] = True
        print('cancel verified', kind)
        if kind == 'operation':
            _select(b, origin, good)
            save = b.save_edit
            def fail(role, path, value):
                if role == 'middle':
                    raise RuntimeError('D06 save middle')
                save(role, path, value)
            with patch.object(b, 'save_edit', fail):
                result = repair(b, missing, good, lambda _: True)
            print('rollback', result)
            require(result.code == 'RECOVERED' and 'D06 save middle' in str(result.warnings)
                    and _hashes(files) == initial and inspect_break(b) == missing
                    and pending(folder) is None, 'Не подтверждён откат')
            report['rollback'] = result.code
        if kind != 'file':
            _select(b, origin, good)
        result = repair(b, missing, good, lambda _: True)
        print(kind, result)
        require(result.code == 'LINK_REPAIRED' and result.revision == 3
                and pending(folder) is None and all(digest(result.backup/p.name) == initial[r]
                for r,p in files.items()), 'Не подтверждено восстановление')
    with _window(app, files, 'root') as b:
        after = capture(b, Duck())
        require(after.root == replace(original['root'], revision=3)
                and all(child == replace(original[r], revision=3) for r,child in after.children.items())
                and not after.changes and not after.conflicts and not after.movements,
                'Изменились размеры или связи')
        report.update(code=result.code, actual=dict(after.actual), after=_hashes(files))
    return report


def run_d06():
    app = WindowsCom().attach()
    check_session(app)
    with connect(launch(app)) as lease:
        run = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
        run.mkdir()
        print(run)
        report = dict(version=list(app.GetSystemVersion()[1:]))
        try:
            for kind in ('occurrence', 'operation', 'file'):
                parent = guard_path(run, run/kind)
                parent.mkdir()
                _create(run, lease, parent, nominal())
                folder = parent/'Утка'
                files = {'root':folder/'Утка.a3d', **{
                    r:folder/f'Утка — {s}.m3d' for r,s in Duck().suffixes().items()}}
                original = _damage(app, files, kind)
                report[kind] = _case(app, files, original, kind, run)
                lease.assert_current()
                check_session(app)
                require(app.EnableTaskAccess, 'Не возвращён ввод')
        except Exception as exc:
            write_report(run, dict(report, error=repr(exc)))
            raise
        write_report(run, report)
    print('PASS D06')
    return 0
