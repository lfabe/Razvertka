"""Explicitly recover one binding. The original, broken records remain the rollback target."""
from dataclasses import dataclass, replace
from pathlib import Path

from .edit import _affected, _foreign, _save, commit_change
from .files import check_files, component, inspect_path, require
from .inspect import _read, assert_fresh
from .journal import _identity, _stamp, pending
from .model import Outcome
from .records import Child, Root, dump, element_for, match
from .recovery import readback


@dataclass(frozen=True)
class BrokenLink:
    kind: str
    role: str
    feature: str | None
    expected: str
    reason: str
    root: Root
    origin: str
    path: Path
    directory: tuple
    hashes: tuple


def _only(items):
    require(len(items) == 1, 'Требуется ровно одна потерянная связь.', 'UNVERIFIED_LINK')
    return items[0]


def _broken(backend, root, children):
    missing = [('occurrence', r, None) for r in backend.broken_ids('root', root)]
    for role, child in children.items():
        missing.extend(('operation', role, k) for k in backend.broken_ids(role, child))
    return _only(missing)


def inspect_break(backend) -> BrokenLink:
    with backend.inspecting() as (origin, path):
        folder = path.parent
        require(pending(folder) is None, 'Сначала завершите восстановление.', 'RECOVERY_REQUIRED')
        first = backend.envelope(origin, path)
        dump(first)
        base = path if origin == 'root' else folder/first.root_file
        root = first if origin == 'root' else backend.envelope('root', base)
        dump(root)
        files = {'root':base, **{l.role:folder/l.file for l in root.links}}
        check_files(files)
        require(files.get(origin) == path, 'Не подтверждена исходная вкладка.', 'UNVERIFIED_LINK')
        hashes = {r:_stamp(p, missing=True) for r,p in files.items()}
        absent = [r for r,h in hashes.items() if h is None]
        if absent:
            kind, role, key = 'file', _only(absent), None
            expected = files[role].name
            reason = (f'Не найден {expected}. Выберите оригинал в папке сборки. '
                      'Если он утрачен, сначала верните его из проверенной копии.')
        else:
            children = {l.role:backend.envelope(l.role, files[l.role]) for l in root.links}
            match(root, children)
            kind, role, key = _broken(backend, root, children)
            if key:
                expected = children[role].record.features[key]
                reason = f'Не найдена операция {key} в {files[role].name}. Выделите её в дереве детали.'
            else:
                expected = next(l.occurrence for l in root.links if l.role == role)
                reason = f'Выделите в сборке вхождение {files[role].name}.'
        return BrokenLink(kind, role, key, expected, reason, root, origin, path, tuple(_identity(folder)),
                          tuple((r, h and h['sha256']) for r,h in hashes.items()))


def project(value, change):
    """Apply exactly one ID or relative name to a copy, never to the model."""
    role, kind, new = change['role'], change['kind'], change['new']
    if isinstance(value, Root) and kind in ('file', 'occurrence'):
        name = 'file' if kind == 'file' else 'occurrence'
        value = replace(value, links=tuple(replace(l, **{name:new}) if l.role == role else l
                                           for l in value.links))
    elif isinstance(value, Child) and value.role == role and kind == 'operation':
        record = value.record
        features = {**record.features, change['feature']:new}
        value = replace(value, record=replace(record, features=features))
    dump(value)
    return value


def verify_break(backend, root, children, folder, change):
    if change['kind'] == 'file':
        original = next(l.file for l in root.links if l.role == change['role'])
        require(inspect_path(folder/original, missing=True) is None,
                'Исходный путь снова занят.', 'STALE_SNAPSHOT')
    else:
        require(_broken(backend, root, children) ==
                (change['kind'], change['role'], change['feature']),
                'Изменилась исходная поломка.', 'STALE_SNAPSHOT')


def _verify(snapshot):
    layout = snapshot._element.plan_change(dict(snapshot.root.inputs), snapshot.measurements)
    require(not snapshot.conflicts and not snapshot.changes and not snapshot.moved(layout)
            and not _affected(snapshot, layout)
            and all(not snapshot._element.moved(l.pose, snapshot.placements[l.role].pose, layout)
                    for l in snapshot.root.links),
            'Размеры или положения не подтверждают выбранную связь.', 'UNVERIFIED_MEMBER')
    return layout


def _apply(backend, before, change, journal):
    revision = before.root.revision + 1
    root = replace(project(before.root, change), revision=revision)
    children = {r:replace(project(c, change), revision=revision) for r,c in before.children.items()}
    match(root, children)
    for role, value in [*children.items(), ('root', root)]:
        journal.verify_edit()
        backend.open_edit(role, before.root if role == 'root' else before.children[role])
        _save(backend, journal, role, value, repairing=True)
    after = readback(backend, journal, root, children, before._element)
    warnings = backend.verify_joints(_verify(after))
    require(before.measurements == after.measurements and before.placements == after.placements
            and all(before.states[r].fingerprint == s.fingerprint for r,s in after.states.items()),
            'После восстановления изменилась геометрия.', 'UNVERIFIED_MEMBER')
    backend.confirm(before.origin, before.files[before.origin])
    return Outcome('LINK_REPAIRED', revision, warnings + _foreign(before.foreign, after), journal.backup)


def repair(backend, missing: BrokenLink, candidate, confirm) -> Outcome:
    if candidate is None:
        return Outcome('CANCELLED', None, (), None)
    if missing.kind == 'file':
        require(isinstance(candidate, Path) and candidate.parent == missing.path.parent,
                'Выберите оригинал в папке сборки.', 'UNVERIFIED_LINK')
        inspect_path(candidate)
        new = component(candidate.name)
    else:
        require(type(candidate) is str and candidate.strip() and candidate != missing.expected,
                'Нужно выбрать другую операцию или вхождение.', 'UNVERIFIED_LINK')
        new = candidate
    change = dict(kind=missing.kind, role=missing.role, feature=missing.feature, new=new)

    def preview():
        require(inspect_break(backend) == missing, 'Перечитайте комплект.', 'STALE_SNAPSHOT')
        with backend.inspecting() as (origin, path):
            require((origin, path) == (missing.origin, missing.path),
                    'Изменилось окно команды.', 'STALE_SNAPSHOT')
            if missing.kind != 'file':
                require(backend.selected(missing) == candidate,
                        'Изменилось выделение в дереве.', 'STALE_SNAPSHOT')
            element = element_for(missing.root.key, missing.root.algorithm)
            snap = _read(backend, element, origin, path, repair=change)
            require(snap.root == missing.root and all(not sha or snap.states[r].sha256 == sha
                    for r,sha in missing.hashes), 'Изменились исходные файлы.', 'STALE_SNAPSHOT')
            _verify(snap)
            return snap

    before = preview()
    question = (f'Восстановить связь {missing.feature or missing.role} с {new}?\n'
                'Сохранённые документы будут закрыты и открыты заново.\n'
                + '\n'.join(map(str, before.files.values())) + f'\nРезерв {before.backup}')
    if confirm(question) is not True:
        return Outcome('CANCELLED', None, (), None)

    def recheck():
        assert_fresh(before, preview())
        return True

    return commit_change(backend, before, lambda j: _apply(backend, before, change, j),
                         recheck=recheck, proposal=dict(inputs=dict(before.root.inputs),
                                                        rebuilt=[], repair=change))
