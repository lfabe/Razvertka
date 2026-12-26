"""Crash recovery for a local kit. The caller holds files.lock across the command.

Only the process that issued intent may acknowledge a save. A restarted command
can verify a completed set, roll back known bytes, or isolate an incomplete create.
No function here confirms CAD geometry or interprets a model's revision.
"""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from uuid import UUID, uuid4

from .files import check_files, component, inspect_path, require, vacant, writable
from .model import KitError


_ACTIVE = '.razvertka-pending.json'
_ARCHIVE = 'razvertka-history.json'


def _check(ok, message):
    require(ok, message, 'RECOVERY_REQUIRED')


def _io(fn):
    @wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, ValueError, TypeError, RecursionError, OverflowError) as exc:
            raise KitError('RECOVERY_REQUIRED', f"Ошибка файлов комплекта ({fn.__name__}): {exc}") from exc
    return call


def _json(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(',', ':')).encode('ascii')


def _pack(state):
    # Exact canonical bytes also reject duplicate fields and partially written JSON.
    return _json(dict(state, checksum=hashlib.sha256(_json(state)).hexdigest()))


def _stamp(path, *, missing=False):
    info = inspect_path(path, missing=missing)
    if info is None:
        return None
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    after = inspect_path(path)
    _check(os.path.samestat(info, after) and info.st_size == after.st_size
           and info.st_mtime_ns == after.st_mtime_ns, f"Файл изменился при чтении: {path}")
    return dict(size=info.st_size, sha256=digest)


def _flush(stream):
    stream.flush()
    os.fsync(stream.fileno())


def _copy(src, dst, expected):
    inspect_path(src)
    with src.open('rb') as source, dst.open('xb') as target:
        shutil.copyfileobj(source, target)
        _flush(target)
    _check(_stamp(dst) == expected, f"Не подтверждена копия {dst}")


@contextmanager
def _temporary(folder):
    """Only remove a temporary file if it is still the one we created."""
    path = folder/('.razvertka-'+uuid4().hex+'.tmp')
    identity = None
    try:
        with path.open('xb') as stream:
            identity = path.lstat()
            yield path, stream
    finally:
        if identity is not None and path.exists() and os.path.samestat(path.lstat(), identity):
            path.unlink()


def _publish(path, raw, previous=None):
    with _temporary(path.parent) as (temp, stream):
        stream.write(raw)
        _flush(stream)
        stream.close()
        _check(temp.read_bytes() == raw, f"Повреждён временный журнал {temp}")
        if previous is None:
            _check(inspect_path(path, missing=True) is None, f"Журнал уже существует: {path}")
            if os.name == 'nt':
                os.rename(temp, path)  # No overwriting another operation.
            else:
                os.link(temp, path)
        else:
            inspect_path(path)
            _check(path.read_bytes() == previous, f"Изменился журнал {path}")
            os.replace(temp, path)
    inspect_path(path)
    _check(path.read_bytes() == raw, f"Не подтверждена запись журнала {path}")


def _uuid(value):
    return type(value) is str and str(UUID(value)) == value


def _snapshot(snapshot, files):
    _check(type(snapshot) is dict and _uuid(snapshot.get('instance'))
           and type(snapshot.get('revision')) is int and snapshot['revision'] > 0
           and type(snapshot.get('origin')) is str and snapshot['origin'] in files,
           "Для снимка нужны UUID комплекта, ревизия и исходная роль.")
    _check(json.loads(_json(snapshot)) == snapshot, "Нужен сериализуемый снимок комплекта.")


def _identity(folder):
    info = inspect_path(folder, directory=True)
    return [info.st_dev, info.st_ino]


def backup_path(folder: Path) -> Path:
    """Generate the proposed sibling path for the confirmation form. Never creates it."""
    return folder.parent/f'{folder.name}.backup-{uuid4().hex}'


def _reserve(folder, backup, original):
    _check(isinstance(backup, Path) and backup.parent == folder.parent and backup != folder,
           "Резерв должен быть в новой соседней папке.")
    vacant(backup)
    size = sum(item['size'] for item in original.values())
    _check(shutil.disk_usage(folder).free >= 2*size + 1024*1024,
           f"Недостаточно места для резерва и восстановления в {folder.parent}")
    backup.mkdir()
    _check(backup.stat().st_dev == folder.stat().st_dev, "Резерв на другом томе.")
    token = backup.name.removeprefix(folder.name+'.backup-')
    return str(UUID(hex=token)) if re.fullmatch('[0-9a-f]{32}', token) else str(uuid4())


def _backup(files, backup, original):
    for role, src in files.items():
        _copy(src, backup/src.name, original[role])
    for role, src in files.items():
        _check(_stamp(src) == original[role] == _stamp(backup/src.name),
               f"При резервировании изменился файл {src}")


def _validate(state, folder):
    fields = {'version', 'operation', 'mode', 'folder', 'directory_id', 'backup', 'backup_id',
              'snapshot', 'names', 'original', 'saved', 'phase', 'intent'}
    _check(type(state) is dict and state.keys() == fields and type(state['version']) is int
           and state['version'] == 1 and _uuid(state['operation']), "Неизвестный журнал комплекта.")
    _check(state['folder'] == str(folder) and state['directory_id'] == _identity(folder),
           f"Журнал принадлежит другой папке: {folder}")
    names = state['names']
    _check(type(names) is dict, "Нет списка документов.")
    files = {r: folder/component(name) for r, name in names.items()}
    check_files(files)
    _snapshot(state['snapshot'], files)
    edit = state['mode'] == 'edit'
    phases = {'ready', 'saving', 'saved'}
    if edit:
        phases.update(('restoring', 'restored'))
        backup = folder.parent/component(state['backup'])
        _check(backup != folder and state['backup_id'] == _identity(backup),
               f"Подмена каталога резерва {backup}")
    else:
        phases.add('incomplete')
        _check(state['mode'] == 'create' and state['backup'] is None and state['backup_id'] is None,
               "Неизвестный режим журнала.")
    original, saved = state['original'], state['saved']
    _check(type(original) is dict and original.keys() == (names.keys() if edit else set())
           and type(saved) is dict and saved.keys() <= names.keys(), "Неверный состав сумм.")
    for item in (*original.values(), *saved.values()):
        _check(type(item) is dict and item.keys() == {'size', 'sha256'}
               and type(item['size']) is int and item['size'] >= 0
               and type(item['sha256']) is str and re.fullmatch('[0-9a-f]{64}', item['sha256']),
               "Неверный размер или сумма файла.")
    phase, role = state['phase'], state['intent']
    _check(phase in phases and (role in names if phase == 'saving' else role is None)
           and not (phase == 'ready' and saved) and not (phase == 'saved' and not saved),
           "Неизвестная фаза или роль журнала.")


class Journal:
    def __init__(self, folder, state):
        self.folder = folder
        self._state = state
        self._raw = _pack(state)
        # Recovery can verify or roll back. It cannot issue or acknowledge new writes.
        self._may_save = False
        self._issued = None

    @property
    def path(self):
        return journal_path(self.folder)

    @property
    def phase(self):
        return self._state['phase']

    @property
    def mode(self):
        return self._state['mode']

    @property
    def snapshot(self):
        return deepcopy(self._state['snapshot'])

    @property
    def backup(self):
        name = self._state['backup']
        return self.folder.parent/name if name else None

    @property
    def files(self):
        return {r: self.folder/name for r, name in self._state['names'].items()}

    @property
    def saved_hashes(self):
        return {r: v['sha256'] for r, v in self._state['saved'].items()}

    @property
    def created(self):
        return {r: p for r, p in self.files.items() if self.mode == 'create' and r in self._state['saved']}

    @classmethod
    @_io
    def begin(cls, files: dict, mode: str, snapshot: dict, *, backup: Path | None = None,
              expected_hashes=None):
        _check(mode in ('edit', 'create'), "Неизвестный режим комплекта.")
        folder = check_files(files, creating=mode == 'create')
        _snapshot(snapshot, files)
        original = {}
        if mode == 'create':
            _check(backup is None, "При создании резерв не используется.")
            operation = str(uuid4())
            folder.mkdir()  # Atomic name reservation before the caller locks the new folder.
        else:
            _check(pending(folder) is None, f"Сначала завершите предыдущую операцию в {folder}")
            _check(inspect_path(folder/_ARCHIVE, missing=True) is None,
                   f"Нельзя изменять резервную копию в {folder}")
            for path in files.values():
                writable(path)
            original = {r: _stamp(p) for r, p in files.items()}
            if expected_hashes is not None:
                _check(expected_hashes == {r: s['sha256'] for r, s in original.items()},
                       'Файлы изменились перед резервированием.')
            if backup is None:
                backup = backup_path(folder)
            operation = _reserve(folder, backup, original)
        state = dict(version=1, operation=operation, mode=mode, folder=str(folder),
                     directory_id=_identity(folder), backup=backup.name if backup else None,
                     backup_id=_identity(backup) if backup else None, snapshot=deepcopy(snapshot),
                     names={r: p.name for r, p in files.items()}, original=original, saved={},
                     phase='ready', intent=None)
        _validate(state, folder)
        j = cls(folder, state)
        if backup:
            # Bind the original hashes to this operation independently of the active file.
            _publish(backup/_ARCHIVE, j._raw)
            _backup(files, backup, original)
        _publish(j.path, j._raw)
        j._may_save = True
        return j

    def _current(self):
        _validate(self._state, self.folder)
        inspect_path(self.path)
        _check(self.path.read_bytes() == self._raw, f"Журнал изменился: {self.path}")
        if self.backup:
            archive = self.backup/_ARCHIVE
            inspect_path(archive)
            _check(archive.read_bytes() in (self._initial(), self._raw),
                   f"Не совпадает исходная запись резерва {archive}")

    def _initial(self):
        return _pack(dict(self._state, phase='ready', intent=None, saved={}))

    def _write(self, **changes):
        state = dict(self._state, **changes)
        _validate(state, self.folder)
        raw = _pack(state)
        _publish(self.path, raw, self._raw)
        self._state, self._raw = state, raw

    def _verify(self, *, recovery=False, restored=False, partial_restore=False):
        """Check the entire set before replacing even the first destination."""
        changed = []
        for role, path in self.files.items():
            if recovery:
                writable(path, exclusive=True)
            original = self._state['original'].get(role)
            if self.backup:
                copy = self.backup/path.name
                _check(_stamp(copy) == original, f"Изменён резерв {copy}")
            actual = _stamp(path, missing=self.mode == 'create')
            expected = self._state['saved'].get(role, original)
            if actual == original and (recovery or restored or partial_restore):
                continue
            _check(not restored and actual == expected, f"Неподтверждённое содержимое {path}")
            if actual != original:
                changed.append(role)
        return changed

    @property
    def complete(self):
        return self.phase == 'saved' and self.saved_hashes.keys() == self.files.keys()

    @property
    def original_hashes(self):
        return {r: item['sha256'] for r, item in self._state['original'].items()}

    @property
    def location(self):
        role = self._state['intent']
        return f'{self.phase} ({self.files[role]})' if role else self.phase

    @_io
    def check_restart(self):
        """No writes or exclusive probes while the initiating document is open."""
        self._current()
        if self.mode == 'edit' or self.complete:
            self._verify(restored=self.phase == 'restored', partial_restore=self.phase == 'restoring')

    @_io
    def verify_edit(self) -> None:
        """Check every working and backup file before opening any document."""
        self._current()
        _check(self.mode == 'edit' and self.phase in ('ready', 'saved', 'restored'),
               'Нельзя открыть комплект в незавершённой фазе записи.')
        self._verify(restored=self.phase == 'restored')

    @_io
    def intent(self, role: str) -> None:
        self._current()
        _check(self._may_save and self.phase in ('ready', 'saved') and role in self.files
               and (self.mode == 'edit' or role not in self._state['saved']),
               f"Сохранение роли {role} недопустимо в фазе {self.phase}")
        self._verify()
        self._write(phase='saving', intent=role)
        self._issued = role

    @_io
    def saved(self, role: str) -> None:
        _check(self.phase == 'saving' and role == self._issued == self._state['intent'],
               "Нет подтверждённой команды сохранения в этом сеансе.")
        self._issued = None  # A failed flush must never authorize a second, different hash.
        self._current()
        saved = dict(self._state['saved'])
        saved[role] = _stamp(self.files[role])
        self._write(phase='saved', saved=saved, intent=None)

    @_io
    def restore_files(self, *, verify_owner=None) -> None:
        self._current()
        _check(self.mode == 'edit', "Для нового комплекта нет исходных файлов.")
        if self.phase == 'restored':
            self._verify(restored=True)
            return
        _check((self.backup/_ARCHIVE).read_bytes() == self._initial(),
               "Завершите подтверждение уже архивированной операции.")
        changed = self._verify(recovery=True)
        # A stamp taken after Save can describe a replacement made during that
        # call. The CAD layer checks every affected envelope before any write.
        if verify_owner is not None:
            for role in sorted(changed, key=lambda r: r == 'root'):
                self._current()
                stamp = self._state['saved'][role]
                path = self.files[role]
                _check(_stamp(path) == stamp, f"Файл изменился перед проверкой {path}")
                verify_owner(role, path)
                _check(_stamp(path) == stamp, f"Файл изменился при проверке {path}")
            _check(set(self._verify(recovery=True)) == set(changed),
                   "Комплект изменился при проверке принадлежности.")
        self._write(phase='restoring', intent=None)
        self._issued = None
        with ExitStack() as stack:
            staged = {}
            for role in sorted(changed, key=lambda r: r == 'root'):
                src = self.backup/self.files[role].name
                # The verified sibling is on the same volume. If the process exits
                # between replacements, unused copies stay out of the working kit.
                temp, stream = stack.enter_context(_temporary(self.backup))
                with src.open('rb') as source:
                    shutil.copyfileobj(source, stream)
                _flush(stream)
                stream.close()
                _check(_stamp(temp) == self._state['original'][role],
                       f"Не подтверждена копия для восстановления {temp}")
                staged[role] = temp
            _check(set(self._verify(recovery=True)) == set(changed),
                   "Комплект изменился при подготовке восстановления.")
            for role, temp in staged.items():
                self._current()
                dst = self.files[role]
                _check(_stamp(temp) == self._state['original'][role]
                       and _stamp(dst) == self._state['saved'][role],
                       f"Файл изменился перед восстановлением {dst}")
                os.replace(temp, dst)
        self._verify(restored=True)
        self._write(phase='restored')

    @_io
    def verify_created(self, *, open_root=False) -> None:
        """Do not open a partial or replaced set, or claim an unexpected file."""
        self._current()
        _check(self.mode == 'create' and self.phase == 'saved'
               and self._state['saved'].keys() == self.files.keys(), "Не все документы сохранены.")
        self._verify()
        expected = {*self.files.values(), self.path, self.folder/'.razvertka.lock'}
        if open_root:
            # During readback v24 owns a hidden, read-only marker until the tab closes.
            # For a 7-character stem '~$' replaces the first character,
            # for 8 or more it replaces two. Short stems keep every character.
            root = self.files['root']
            skip = min(2, max(0, len(root.stem)-6))
            marker = self.folder/('~$'+root.name[skip:-1]+'~')
            info = inspect_path(marker, missing=True)
            flags = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_READONLY
            if info and getattr(info, 'st_file_attributes', 0) & flags == flags:
                expected.add(marker)
        _check(all(p in expected for p in self.folder.iterdir()),
               f"В папке комплекта появился посторонний файл: {self.folder}")

    @_io
    def isolate(self) -> None:
        """Quarantine in place. A folder may contain documents we do not own."""
        self._current()
        _check(self.mode == 'create', "Изолировать можно только новый комплект.")
        self._write(phase='incomplete', intent=None)
        self._issued = None

    @_io
    def finish(self) -> None:
        """Call only after reopening the kit and confirming the model in CAD."""
        self._current()
        restored = self.phase == 'restored'
        _check(restored or (self.phase == 'saved' and self._state['saved'].keys() == self.files.keys()),
               "Запись или восстановление комплекта не завершены.")
        self._verify(restored=restored)
        self._may_save = False
        if self.backup:
            archive = self.backup/_ARCHIVE
            if archive.read_bytes() != self._raw:
                _publish(archive, self._raw, self._initial())
            _check(archive.read_bytes() == self._raw, f"Изменён архив журнала {archive}")
        self._current()
        self.path.unlink()


def journal_path(folder: Path) -> Path:
    return folder/_ACTIVE


def has_marker(folder: Path) -> bool:
    # Standalone models can live on network or redirected drives. A dangling
    # link, a directory or an unreadable marker must still fail closed.
    try:
        journal_path(folder).lstat()
    except FileNotFoundError:
        return False
    return True


@_io
def pending(folder: Path) -> Journal | None:
    if not has_marker(folder):
        return None
    inspect_path(folder, directory=True)
    path = journal_path(folder)
    if inspect_path(path, missing=True) is None:
        return None
    raw = path.read_bytes()
    try:
        state = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise KitError('RECOVERY_REQUIRED', f'Повреждён журнал {path}') from exc
    _check(type(state) is dict and 'checksum' in state, f"Повреждён журнал {path}")
    del state['checksum']
    _check(_pack(state) == raw, f"Не совпадает контрольная сумма журнала {path}")
    _validate(state, folder)
    return Journal(folder, state)
