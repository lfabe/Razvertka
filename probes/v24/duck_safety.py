"""Additional acceptance for a closed substituted component and small penetrations.

Use only with permission on an empty v24 session and the name of a passed D08 run.
"""
from dataclasses import replace
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture, validate_change
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.recovery import resume
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24 import assembly
from razvertka.kompas_v24.session import connect
from .duck_d05 import Interrupt, _files, _hashes
from .duck_delivery import verify_delivery
from .duck_inspect import _window
from .duck_live import _load, _state
from .duck_probe import RUNS, WindowsCom, guard_path, launch, require
from .duck_trial import write_report


def _copy(source, dest, expected):
    dest.mkdir()
    files = _files(dest)
    for role, path in _files(source).items():
        with guard_path(dest, files[role]).open('xb') as target:
            target.write(guard_path(source, path).read_bytes())
    require(_hashes(files) == expected, 'Изменился образец D08.')
    return files


def _substitution(app, files, other):
    with _window(app, files, 'root') as backend:
        before = capture(backend, Duck())
        save, retire = backend.save_edit, backend.retire

        def swap(role, path, value):
            require(role == 'left' and path == files['left'], 'Другая точка сохранения.')
            save(role, path, value)
            retire(role, value)
            # Only touch the fresh copy. Inject before Journal.saved sees the new bytes.
            with path.open('wb') as stream:
                stream.write(other['left'].read_bytes())

        with patch.object(backend, 'save_edit', swap), patch.object(backend, 'retire', side_effect=Interrupt):
            try:
                edit(backend, before, dict(before.actual, B2=48.))
            except Interrupt:
                pass
            else:
                raise ValueError('Не достигнуто прерывание после подмены.')

    hashes = _hashes(files)
    folder = files['root'].parent
    j = pending(folder)
    require(j.saved_hashes == {'left': hashes['left']} and hashes['left'] != j.original_hashes['left'],
            'Не зарегистрирована сумма подмены.')
    for entry in ('right', 'root'):
        with _window(app, files, entry) as backend:
            out = resume(backend, folder, lambda _: True)
            print(entry, out.code, out.warnings[0], flush=True)
            require(out.code == 'RECOVERY_REQUIRED' and str(files['left']) in ' '.join(out.warnings)
                    and _hashes(files) == hashes and pending(folder).phase == 'saved'
                    and _hashes(_files(j.backup)) == j.original_hashes, 'Изменена подмена или резерв.')
    return True


def _joints(app, files):
    duck = Duck()
    with _window(app, files, 'middle') as b:
        snap = capture(b, duck)
        out = edit(b, snap, dict(snap.actual))
        require(out.code == 'UNCHANGED' and Path(app.ActiveDocument.PathName) == files['middle'],
                f'Изменён исходный комплект. {out}')
        print('unchanged from middle', flush=True)
    with _window(app, files, 'root') as b:
        snap = capture(b, duck)
        layout = duck.plan_change(dict(snap.actual), snap.measurements)
        link = snap.root.links[0]
        normal = layout.joints[0].normal
        shifted = tuple(x+.0005*n for x,n in zip(link.pose.origin, normal))
        with b.exclusive(files['root'].parent, on_success=None):
            h = b.session.activate('root')
            view = assembly._Assembly(h)
            with h.borrow_input():
                part = view.find(link, files[link.role])
                view.move(part, replace(link.pose, origin=shifted), link.role)
                require(view.native.RebuildDocument(), 'Не применён сдвиг.')
            try:
                b.verify_joints(layout)
            except KitError as exc:
                require(exc.code == 'PENETRATION', str(exc))
            else:
                raise ValueError('Не подтверждено проникновение.')
            h.assert_current()
            h.document.Save()
            require(not h.document.Changed, 'Сдвиг не сохранён.')
    hashes = _hashes(files)
    with _window(app, files, 'right') as b:
        snap = capture(b, duck)
        require(snap.movements == ('left',), 'Сдвиг не обнаружен.')
        try:
            validate_change(snap, {'B3': 35.})
        except KitError as exc:
            require(exc.code == 'SYNC_REQUIRED', str(exc))
        else:
            raise ValueError('Соседу разрешено исправление сдвига.')
    require(_hashes(files) == hashes, 'Изменены файлы при отказе.')
    with _window(app, files, 'root') as b:
        snap = capture(b, duck)
        result = edit(b, snap, dict(snap.actual))
        require(result.code == 'UPDATED' and not capture(b, duck).movements, str(result))
        print('position corrected by assembly', result.revision, flush=True)
    return True


def run(name):
    source = guard_path(RUNS, RUNS/name)
    require(source.parent == RUNS and source.name.startswith('D222-'), 'Ожидался образец D08.')
    base = _load(source/'report.json')
    verify_delivery(base)
    folder = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
    folder.mkdir()
    print(folder, flush=True)
    a = _copy(source/'local'/'Утка', folder/'substitute', base['local']['after'])
    b = _copy(source/'installed'/'Утка', folder/'move', base['installed_rtw']['after'])
    app = WindowsCom().attach()
    report = dict(before=_state())
    with connect(launch(app)) as lease:
        report['substitution'] = _substitution(app, a, b)
        report['joints'] = _joints(app, b)
        lease.assert_current()
        report['after'] = _state()
        require(report['before'] == report['after'], 'Изменились подключения.')
    write_report(folder, report)
    print('PASS D08 additional', flush=True)


if __name__ == '__main__':
    run(*sys.argv[1:])
