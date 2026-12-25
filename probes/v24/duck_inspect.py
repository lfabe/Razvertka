"""Opt-in check for task 9. Copy the verified first kit from a D03 run."""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from razvertka.composite.inspect import assert_fresh, capture, validate_change
from razvertka.composite.model import KitError
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24.kit_backend import KitBackend
from razvertka.kompas_v24.kit_session import KitSession
from razvertka.kompas_v24.kit_storage import capture_member, read_envelope
from razvertka.kompas_v24.session import connect
from ruled_lap_v24 import WindowsCom
from .duck_probe import RUNS, _BorrowedApp, check_session, digest, guard_path, launch, require
from .duck_trial import write_report


@contextmanager
def _window(app, files, origin):
    check_session(app)
    doc = app.Documents.Open(str(files[origin]), True, False)
    try:
        with connect(launch(app, doc), backend=_BorrowedApp(app), interactive=True) as lease:
            kit = KitSession(lease, read_envelope=read_envelope)
            yield KitBackend(kit)
    finally:
        while app.Documents.Count:
            active = app.ActiveDocument
            require(active is not None and Path(active.PathName) in files.values()
                    and not active.Changed, 'Не подтверждено чистое тестовое окно')
            require(active.Close(0), 'Отказ закрытия тестовой вкладки')
        check_session(app)


def _inspect(app, files, origin, extended):
    with _window(app, files, origin) as backend:
        before = capture(backend, Duck())
        require(not any(before.foreign.values()), 'Служебный узел принят за стороннюю операцию')
        print(origin, dict(before.actual), before.movements, flush=True)
        require(before.origin == origin and Path(app.ActiveDocument.PathName) == files[origin],
                'Не вернулось исходное окно')
        current = capture(backend, Duck())
        assert_fresh(before, current)
        require(not before.conflicts and abs(before.actual['H']-300.) < .001
                and abs(before.actual['L1']-(210. if extended else 200.)) < .001
                and abs(before.actual['L3']-(860. if extended else 850.)) < .001,
                'Неверное чтение фактической геометрии')
        if origin == 'middle':
            plan = validate_change(before, dict(before.actual, L=6., B2=42.))
            require(plan.members[1].inputs['B'] == 42., 'Не подтверждена правка собственного шва')
            try:
                validate_change(before, dict(before.actual, B1=1.))
            except KitError as e:
                require(e.code == 'FORBIDDEN', 'Другая причина отказа')
            else:
                raise ValueError('Разрешена правка соседнего шва')
        else:
            validate_change(before, dict(before.actual))
        return before


def _extend(app, files):
    with _window(app, files, 'left') as backend:
        kit = backend.session
        h = kit.bind('left', app.ActiveDocument, files['left'])
        with kit.exclusive(files['left'].parent):
            child = kit.confirm_source(h)
            snap = capture_member(h, child)
            shell = snap.tree.roles['shell']
            api = WindowsCom()
            with h.borrow_input():
                body = api.query(shell, 'ISheetMetalBody')
                h.assert_current()
                body.SetDepth(True, body.Depth(True)+10.)
                require(shell.Update() and api.query(h.document, 'IKompasDocument3D').RebuildDocument(),
                        'Не удалось удлинить обечайку')
                h.assert_current()
                h.document.Save()
                require(not h.document.Changed and read_envelope(h.document) == child,
                        'Изменилась запись при правке обечайки')


def run(source):
    require(re.fullmatch(r'D222-[a-f0-9]{32}', source), 'Нужна папка контрольного D03')
    folder = guard_path(RUNS, RUNS/source)
    report = json.loads(guard_path(folder, folder/'report.json').read_text('utf-8'))
    original = guard_path(folder, folder/'first'/'Утка')
    names = {'root': 'Утка.a3d', **{r: f'Утка — {s}.m3d' for r, s in Duck().suffixes().items()}}
    app = WindowsCom().attach()
    check_session(app)
    with connect(launch(app)) as lease:
        dest = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
        dest.mkdir()
        print(dest, flush=True)
        work = guard_path(dest, dest/'Утка')
        work.mkdir()
        files = {r: guard_path(work, work/n) for r, n in names.items()}
        for path in files.values():
            data = guard_path(original, original/path.name)
            require(digest(data) == report['first']['hashes'][path.name], 'Не подтверждён исходный D03')
            with path.open('xb') as out:
                out.write(data.read_bytes())
            require(digest(path) == digest(data), 'Не подтверждена копия')
        before = _inspect(app, files, 'root', False)
        again = _inspect(app, files, 'root', False)
        assert_fresh(before, again, reopened=True)
        _inspect(app, files, 'middle', False)
        _extend(app, files)
        after = _inspect(app, files, 'root', True)
        require(before.root == after.root and before.children == after.children and after.movements,
                'Не подтверждены ручные изменения')
        for r, path in files.items():
            expected = report['first']['hashes'][path.name]
            require(digest(original/path.name) == expected and (digest(path) != expected) == (r == 'left'),
                    'Изменены посторонние файлы')
        lease.assert_current()
        check_session(app)
        write_report(dest, dict(before=before.serializable(), after=after.serializable(),
                                actual=dict(after.actual), movements=after.movements))
        print('PASS inspection')


if __name__ == '__main__':
    run(sys.argv[1])
