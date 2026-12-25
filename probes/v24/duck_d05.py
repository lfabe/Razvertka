"""D05. Run only with explicit permission, using a new kit in an empty v24 session."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch
from uuid import uuid4

from razvertka.composite.edit import edit
from razvertka.composite.files import lock
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.composite.recovery import resume
from razvertka.elements.transition_02.adapter import Duck
from razvertka.kompas_v24.session import connect
from ruled_lap_v24 import WindowsCom
from tests.duck_cases import nominal
from .duck_d03 import _create
from .duck_inspect import _window
from .duck_probe import RUNS, check_session, digest, guard_path, launch, require
from .duck_trial import write_report


class Interrupt(BaseException):
    """Bypass automatic rollback, but let the owner restore GUI input."""


def _files(folder):
    return {'root': folder/'Утка.a3d', **{r: folder/f'Утка — {s}.m3d'
                                       for r, s in Duck().suffixes().items()}}


def _hashes(files):
    return {r: digest(p) for r, p in files.items()}


def _break_edit(app, files, stop, *, unconfirmed=False):
    print('interrupt', stop, flush=True)
    with _window(app, files, 'root') as b:
        before = capture(b, Duck())
        retire, save = b.retire, b.save_edit

        def after(role, value):
            retire(role, value)
            if role == stop:
                raise Interrupt()

        def saving(role, path, value):
            if stop == 'before':
                b.session.retire_edit(b.session.activate(role))
                raise Interrupt()
            save(role, path, value)
            if unconfirmed and role == stop:
                retire(role, value)
                raise Interrupt()

        with patch.object(b, 'retire', after), patch.object(b, 'save_edit', saving):
            try:
                result = edit(b, before, dict(before.actual, B2=42. if before.actual['B2'] > 60. else 75.))
            except Interrupt:
                require(app.EnableTaskAccess and not app.Documents.Count, 'Остались окна или блокировка')
                return
            raise ValueError(f'Не достигнута точка отказа {stop}. {result}')


def _resume(app, files, entry, expected, *, fault=None):
    folder = files['root'].parent
    hashes = _hashes(files)
    journal = pending(folder)
    phase = journal.location
    with _window(app, files, entry) as b:
        def confirm(message):
            require(str(journal.backup) in message, 'Путь резерва не показан')
            return fault != 'cancel'
        failure = nullcontext()
        if fault == 'open':
            failure = patch.object(b, 'resume', side_effect=OSError('D05 open denied'))
        elif fault == 'write':
            failure = patch('razvertka.composite.journal.writable', side_effect=PermissionError('D05 denied'))
        with failure:
            result = resume(b, folder, confirm)
        print(entry, phase, result.code, result.revision, flush=True)
        require(result.code == expected, repr(result))
        message = ' '.join(result.warnings)
        if fault in ('open', 'write'):
            require('D05' in message, 'Не достигнута точка отказа')
        if fault in ('middle', 'right'):
            require(str(files[fault]) in message, f'Не указан спорный файл. {message}')
        if result.code in ('RECOVERED','UPDATED'):
            require(pending(folder) is None and Path(app.ActiveDocument.PathName) == files['root'],
                    'Активная вкладка или журнал')
            snap = capture(b, Duck())
            angle = 90. if expected == 'RECOVERED' else 42.
            require(abs(snap.actual['B2']-angle) < .001 and not snap.conflicts and not snap.movements
                    and result.revision == snap.root.revision == (1 if angle == 90. else 2),
                    'Не подтверждена геометрия после восстановления')
            require(_hashes(files) == (journal.original_hashes if angle == 90. else hashes),
                    'Набор байтов не совпал')
        else:
            require(pending(folder) is not None, 'Потерян журнал')
            require(_hashes(files) == (journal.original_hashes if fault == 'open' else hashes),
                    'Затронуты спорные байты')
            angle = None
    with lock(folder):
        pass
    return dict(entry=entry, phase=phase, expected=expected, code=result.code, revision=result.revision,
                original_revision=journal.snapshot['revision'], measured_B2=angle,
                saved=list(journal.saved_hashes), hashes=_hashes(files), input_restored=app.EnableTaskAccess)


def _worker():
    """The child reads only an explicitly supplied test operation in the D05 sandbox."""
    name, operation, action = json.load(sys.stdin)
    require(re.fullmatch('D222-[0-9a-f]{32}', name), 'Папка прогона')
    run = guard_path(RUNS, RUNS/name)
    folder = guard_path(run, run/'Утка')
    files = _files(folder)
    j = pending(folder)
    require(j and j.files == files and j.backup and j.backup.name == operation and
            j.backup.parent == run and j.mode == 'edit', 'Не подтверждён журнал D05')
    if action == 'break-restore':
        replace = os.replace
        def stop(src, dst):
            replace(src, dst)
            if dst in files.values():
                os._exit(71)  # Only this file-only worker. No CAD handles or input lease.
        with lock(folder), patch('razvertka.composite.journal.os.replace', stop):
            j.restore_files()
        raise ValueError('Не достигнута замена')
    require(action == 'restart' and j.phase == 'restoring', 'Фаза перезапуска')
    app = WindowsCom().attach()
    check_session(app)
    with connect(launch(app)) as lease:
        data = dict(right=_resume(app, files, 'right', 'RECOVERED'))
        _break_edit(app, files, 'root')
        data['root'] = _resume(app, files, 'root', 'UPDATED')
        # Keep the two ambiguous cases isolated. Neither receives a manual repair.
        copy = guard_path(run, run/'external')
        copy.mkdir()
        other = _files(copy)
        for r, path in other.items():
            with path.open('xb') as out:
                out.write(files[r].read_bytes())
        require(_hashes(other) == data['root']['hashes'], 'Не подтверждена копия')
        _break_edit(app, files, 'middle', unconfirmed=True)
        data['unknown'] = _resume(app, files, 'right', 'RECOVERY_REQUIRED', fault='middle')
        _break_edit(app, other, 'left')
        dst = guard_path(run, other['right'])
        require(digest(dst) == data['root']['hashes']['right'], 'Изменена контрольная деталь')
        dst.write_bytes(guard_path(run, other['left']).read_bytes())
        data['external'] = _resume(app, other, 'left', 'RECOVERY_REQUIRED', fault='right')
        lease.assert_current()
        check_session(app)
        require(app.EnableTaskAccess, 'Не возвращён ввод')
    with (run/'restart.json').open('x', encoding='utf-8') as stream:
        json.dump(data, stream)


def _restart(run, files):
    folder = files['root'].parent
    j = pending(folder)
    for action, status in (('break-restore',71), ('restart',0)):
        p = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-u', '-m', 'probes.v24.duck_d05'],
                           input=json.dumps([run.name, j.backup.name, action]), text=True)
        require(p.returncode == status, f'{action} завершился с кодом {p.returncode}')
        with lock(folder):
            if status:
                require(pending(folder).phase == 'restoring' and
                        sum(digest(files[r]) == j.original_hashes[r] for r in j.saved_hashes) == 1,
                        'Не подтверждено прерывание после первой замены')
    return json.loads((run/'restart.json').read_text('utf-8'))


def run_d05():
    app = WindowsCom().attach()
    check_session(app)
    require(app.EnableTaskAccess, 'Доступ к КОМПАСу занят')
    run = guard_path(RUNS, RUNS/('D222-'+uuid4().hex))
    run.mkdir()
    print(run, flush=True)
    folder = run/'Утка'
    files = _files(folder)
    report = dict(version=list(app.GetSystemVersion()[1:]), initial=nominal(), target_B2=42.)
    try:
        with connect(launch(app)) as lease:
            _create(run, lease, run, nominal())
            for stop, entry in [('before','left'), ('left','middle'), ('middle','right'), ('right','root')]:
                _break_edit(app, files, stop)
                if stop == 'left':
                    report['cancel'] = _resume(app, files, entry, 'CANCELLED', fault='cancel')
                    report['write'] = _resume(app, files, entry, 'RECOVERY_REQUIRED', fault='write')
                if stop == 'middle':
                    report['open'] = _resume(app, files, entry, 'RECOVERY_REQUIRED', fault='open')
                if stop != 'right':
                    report[stop] = _resume(app, files, entry, 'RECOVERED')
            lease.assert_current()
            check_session(app)
        # The previous client's COM proxy cannot be reused after the new STA exits.
        report.update(_restart(run, files))
    except Exception as exc:
        write_report(run, dict(report, error=repr(exc)))
        raise
    write_report(run, report)
    print('PASS D05')
    return 0


if __name__ == '__main__':
    _worker()
