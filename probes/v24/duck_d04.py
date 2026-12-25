"""D04. In-place kit changes in a new, disposable folder only."""
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.elements.transition_02.adapter import Duck
from razvertka.elements.cylinder_02.model import _contour
from razvertka.kompas_v24.kit_storage import capture_member, read_envelope
from razvertka.kompas_v24.session import connect
from razvertka.kompas_v24.tree import _items
from ruled_lap_v24 import WindowsCom
from tests.duck_cases import nominal
from .duck_d03 import _create
from .duck_inspect import _window
from .duck_probe import RUNS, check_session, digest, guard_path, launch, require
from .duck_trial import write_report


def _dirty(app, files):
    with _window(app, files, 'root') as backend:
        before = capture(backend, Duck())
        kit = backend.session
        h = kit.activate('right')
        try:
            require(WindowsCom().query(h.document, 'IKompasDocument3D').RebuildDocument()
                    and h.document.Changed, 'Не создана несохранённая правка')
            kit.return_to('root')
            try:
                edit(backend, before, dict(before.actual, H=340.))
            except KitError as e:
                require(e.code == 'UNSAVED' and h.document.Changed and not before.backup.exists(),
                        'Другой отказ или сохранена правка')
                return e.code
            raise ValueError('Не отклонена правка при несохранённом соседе')
        finally:
            kit.activate('right')
            h.assert_current()
            require(Path(h.document.PathName) == files['right'] and h.document.Close(0),
                    'Не закрыта тестовая правка')


def _manual(app, files, hole=False):
    with _window(app, files, 'left') as backend:
        kit = backend.session
        h = kit.bind('left', app.ActiveDocument, files['left'])
        api = WindowsCom()
        with kit.exclusive(files['left'].parent):
            child = kit.confirm_source(h)
            snap = capture_member(h, child)
            native = api.query(h.document, 'IKompasDocument3D')
            with h.borrow_input():
                if hole:
                    top = native.TopPart
                    feature = api.query(snap.tree.roles['shell'], 'IFeature7')
                    op = api.query(top, 'ISheetMetalContainer').SheetMetalHoles.Add()
                    op.Name = 'Отверстие D04'
                    op.BasePlane = top.DefaultObject(2)
                    op.Body = _items(feature.ResultBodies)[0]
                    op.X, op.Y, op.Diameter = 25., -195., 12.
                    op.CutType, op.Depth = 1, 600.
                    require(op.Update() and op.Valid, 'Не построено отверстие')
                else:
                    p = snap.element.unpack(child.record).geometry
                    sketch = api.query(snap.tree.roles['slopeSketch'], 'ISketch')
                    _contour(api, sketch, [(x, 0., z+10.) for x,z in p.contour()], lambda: None)
                h.assert_current()
                require(native.RebuildDocument(), 'Не подтверждена ручная правка')
                h.document.Save()
                require(not h.document.Changed and read_envelope(h.document) == child,
                        'Параметры изменены ручной правкой')


def _case(app, files, role, values, expected, *, interrupt=False):
    print('start', role, values, expected)
    initial = {r: digest(p) for r, p in files.items()}
    with _window(app, files, role) as backend:
        before = capture(backend, Duck())
        print('before', dict(before.actual))
        saved = []
        retire = backend.retire

        def after_save(key, value):
            retire(key, value)
            saved.append(key)
            print('saved', key)
            if interrupt and key == 'middle':
                raise RuntimeError('D04 after middle')

        with patch.object(backend, 'retire', after_save):
            result = edit(backend, before, dict(before.actual, **values))
        print(result.code, result.revision, result.warnings if result.code != expected else '')
        require(result.code == expected, str(result))
        require(Path(app.ActiveDocument.PathName) == files[role], 'Не вернулась исходная вкладка')
        after = capture(backend, Duck())
        require(pending(files['root'].parent) is None, 'Остался активный журнал')
        if result.backup:
            require(all(digest(result.backup/p.name) == initial[r] for r,p in files.items()),
                    'Изменён резерв')
        changes = [r for r, c in after.children.items()
                   if c.record.revision != before.children[r].record.revision]
        if expected == 'UPDATED':
            require(saved == ['left', 'middle', 'right', 'root'], 'Порядок сохранения')
            require(after.root.revision == before.root.revision+1 == result.revision
                    and not after.changes and not after.movements and not after.conflicts,
                    'Расхождение после сохранения')
            require(all(abs(after.actual[k]-v) < .001 for k,v in values.items()), 'Новые параметры')
            require([(l.instance,l.occurrence) for l in before.root.links] ==
                    [(l.instance,l.occurrence) for l in after.root.links], 'Изменились звенья')
            if role == 'middle':
                require(changes == ['middle'], 'Изменилась соседняя геометрия')
        else:
            require(before.serializable() == after.serializable(), 'Не восстановлен снимок')
            require(saved == (['left','middle'] if interrupt else []), 'Неожиданные сохранения')
            require(bool(result.backup) == interrupt, 'Неверное резервирование')
        return dict(code=result.code, old=before.root.revision, new=after.root.revision,
                    actual=dict(after.actual), saved=saved, changed=changes, warnings=result.warnings,
                    original=initial, final={r: digest(p) for r, p in files.items()})


def run_d04():
    app = WindowsCom().attach()
    check_session(app)
    with connect(launch(app)) as lease:
        run = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
        run.mkdir()
        print(run)
        report = dict(version=list(app.GetSystemVersion()[1:]))
        try:
            _create(run, lease, run, nominal())
            folder = run/'Утка'
            files = {'root': folder/'Утка.a3d', **{
                r: folder/f'Утка — {s}.m3d' for r,s in Duck().suffixes().items()}}
            report['one'] = _case(app, files, 'middle', dict(B2=42.), 'UPDATED')
            report['same'] = _case(app, files, 'root', {}, 'UNCHANGED')
            report['all'] = _case(app, files, 'root', dict(B1=55., B2=130., B3=235.,
                                                         D=212., H=325., L3=880.), 'UPDATED')
            # Keep the deliberate dirty-window experiment out of the save sequence.
            # It exercises a different command, on a separate copy with the same UUIDs.
            copy = guard_path(run, run/'unsaved')
            copy.mkdir()
            other = {r: copy/p.name for r,p in files.items()}
            for r, path in other.items():
                with path.open('xb') as out:
                    out.write(files[r].read_bytes())
                require(digest(path) == report['all']['final'][r], 'Не подтверждена копия')
            _manual(app, files)
            failed = _case(app, files, 'root', dict(H=330.), 'RECOVERED', interrupt=True)
            require(abs(failed['actual']['L1']-190.) < .001 and abs(failed['actual']['L3']-870.) < .001,
                    'Утеряна правка эскиза')
            report['failure'] = failed
            _manual(app, files, hole=True)
            report['hole'] = _case(app, files, 'root', dict(L1=210., L3=890.), 'UPDATED')
            error = _case(app, files, 'root', dict(L1=110., L3=790.), 'UPDATED')
            require(any(files['left'].name in w and 'Отверстие D04' in w and '32' in w
                        for w in error['warnings']), 'Не подтверждена ошибка 32')
            report['error32'] = error
            report['unsaved'] = _dirty(app, other)
            require({r: digest(p) for r,p in other.items()} == report['all']['final']
                    and {r: digest(p) for r,p in files.items()} == error['final'],
                    'Несохранённая правка затронула файлы')
            lease.assert_current()
            check_session(app)
        except Exception as exc:
            write_report(run, dict(report, error=repr(exc)))
            raise
        write_report(run, report)
    print('PASS D04')
    return 0
