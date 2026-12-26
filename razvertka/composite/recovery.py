"""Reopen verified bytes and compare the full original, including pre-existing errors."""
from pathlib import Path

from .files import inspect_path, lock, require
from .inspect import _read
from .journal import Journal, has_marker, journal_path, pending
from .model import Outcome
from .records import element_for, load, match


def unresolved(journal, failure):
    return Outcome('RECOVERY_REQUIRED', None,
                   (f'Восстановление не подтверждено. {failure}',
                    f'Фаза {journal.location}. Журнал {journal.path}',
                    f'Резерв {journal.backup}' if journal.backup else 'Создание без резерва.'), journal.backup)


def readback(backend, journal, root, children, element=None, *, repair=None):
    match(root, children)
    origin = journal.snapshot['origin']
    journal.verify_edit()
    backend.resume(journal.files, origin, root, children)
    try:
        result = _read(backend, element, origin, journal.files[origin], journal=journal, repair=repair)
        require(result.root == root and result.children == children,
                'После открытия изменились записи комплекта.', 'UNVERIFIED_LINK')
        return result
    finally:
        backend.confirm(origin, journal.files[origin])


def rollback(backend, journal: Journal) -> Outcome:
    """Called under the same lock. Only the owner releases input and finishes the journal."""
    try:
        snapshot = journal.snapshot
        repair = snapshot.pop('proposal', {}).get('repair')
        root = load(snapshot['root'])
        children = {r: load(v) for r, v in snapshot['children'].items()}
        match(root, children)
        def verify_owner(role, path):
            value = backend.closed_envelope(role, path)
            _check_member(journal, root, children, role, value)

        backend.discard(journal.files)
        journal.restore_files(verify_owner=verify_owner)
        restored = readback(backend, journal, root, children, repair=repair)
        require(restored.serializable() == snapshot,
                'Файлы восстановлены, но исходная модель не подтверждена.', 'RECOVERY_REQUIRED')
        journal.verify_edit()
        return Outcome('RECOVERED', root.revision, (), journal.backup)
    except Exception as failure:
        return unresolved(journal, failure)


def _original(journal):
    """Bind every working path to the independent copy of the initial journal."""
    data = journal.snapshot
    files = journal.files
    if journal.mode == 'create':
        return None, {}
    root = load(data['root'])
    children = {r: load(v) for r, v in data['children'].items()}
    match(root, children)
    view = root
    change = data.get('proposal', {}).get('repair')
    if change:
        from .repair import project
        view = project(root, change)
    require(root.instance == data['instance'] and root.revision == data['revision']
            and data['files'] == {r: str(p) for r, p in files.items()}
            and {link.role: link.file for link in view.links} ==
                {r: p.name for r, p in files.items() if r != 'root'}
            and all(c.root_file == files['root'].name for c in children.values())
            and {r: v['sha256'] for r, v in data['states'].items()} == journal.original_hashes,
            'Исходный снимок не соответствует файлам комплекта.', 'RECOVERY_REQUIRED')
    return root, children


def _check_member(journal, root, children, role, value):
    from .records import Child, Root

    data = journal.snapshot
    path = journal.files[role]
    change = data.get('proposal', {}).get('repair')
    if change:
        from dataclasses import replace
        from .repair import project
        old = root if role == 'root' else children[role]
        expected = replace(project(old, change), revision=old.revision+1)
        saved = role in journal.saved_hashes and journal.phase != 'restored'
        require(value == (expected if saved else old)
                or (journal.phase == 'restoring' and value == old),
                f'Не подтверждена запись при восстановлении связи {path}.', 'UNVERIFIED_LINK')
        return
    if role == 'root':
        known = isinstance(value, Root) and value.instance == data['instance']
        if known and root:
            def links(v):
                return {l.role: (l.key, l.instance, l.occurrence, l.file) for l in v.links}
            known = (value.key, value.algorithm, links(value)) == (root.key, root.algorithm, links(root))
    else:
        known = (isinstance(value, Child) and value.role == role and value.parent == data['instance']
                 and value.root_file == journal.files['root'].name)
        if known and root:
            old, new = children[role].record, value.record
            known = (old.instance, old.element, old.features) == (new.instance, new.element, new.features)
            proposal = data.get('proposal')
            if proposal:
                rebuilt = role in proposal['rebuilt']
                known = known and (new == old or (rebuilt and new.revision == old.revision+1))
                if journal.complete and rebuilt:
                    known = known and new.revision == old.revision+1
            else:
                known = known and (new == old or new.revision == old.revision+1)
    require(known, f'Не подтверждена принадлежность {path}.', 'UNVERIFIED_LINK')
    if root:
        old_value = root if role == 'root' else children[role]
        saved = role in journal.saved_hashes and journal.phase != 'restored'
        if not saved or (journal.phase == 'restoring' and value == old_value):
            require(value == old_value, f'Не подтверждена исходная запись {path}.', 'UNVERIFIED_LINK')
            return
    require(value.revision == data['revision'] + int(root is not None),
            f'Не подтверждена ревизия {path}.', 'UNVERIFIED_LINK')


def _ask(journal, confirm, reason):
    question = (f'{reason} Папка {journal.folder}. Фаза {journal.location}. '
                f'Восстановить ревизию {journal.snapshot["revision"]} из {journal.backup}? '
                'Сохранённые документы комплекта будут закрыты и открыты заново.')
    return confirm(question) is True


def _completed(backend, journal, check, confirm):
    # Lazy imports keep the catalogue independent of recovery on startup.
    from .edit import _affected, _foreign

    files = journal.files
    data = journal.snapshot
    origin = data['origin']
    if journal.mode == 'create':
        element = element_for(data['key'], data['algorithm'])
        journal.verify_created()
    else:
        original = load(data['root'])
        element = element_for(original.key, original.algorithm)
    backend.open_result(files, origin)
    after = _read(backend, element, origin, files[origin], journal=journal)
    check('root', after.root)
    for role, value in after.children.items():
        check(role, value)
    if journal.mode == 'create':
        require((after.root.key, after.root.algorithm, after.root.inputs) ==
                (data['key'], data['algorithm'], data['inputs'])
                and all(c.record.revision == 1 for c in after.children.values()),
                'Не подтверждены параметры создания.', 'UNVERIFIED_LINK')
    elif 'proposal' in data:
        require(after.root.inputs == data['proposal']['inputs'],
                'Изменены согласованные параметры.', 'UNVERIFIED_LINK')
    # Offer a rollback only after proving ownership of the entire new revision.
    try:
        layout = element.plan_change(dict(after.root.inputs), after.measurements)
        require(not after.conflicts and not after.changes and not after.moved(layout)
                and not _affected(after, layout)
                and all(not element.moved(l.pose, after.placements[l.role].pose, layout)
                        for l in after.root.links),
                'Не подтверждены размеры, геометрия или размещения.', 'UNVERIFIED_MEMBER')
        warnings = backend.verify_joints(layout)
        if journal.mode == 'edit':
            warnings += _foreign(data['foreign'], after)
            if data.get('proposal', {}).get('repair'):
                current = after.serializable()
                require(current['measurements'] == data['measurements']
                        and current['placements'] == data['placements']
                        and all(s['fingerprint'] == data['states'][r]['fingerprint']
                                for r, s in current['states'].items()),
                        'После восстановления связи изменилась геометрия.', 'UNVERIFIED_MEMBER')
    except Exception as failure:
        backend.confirm(origin, files[origin])
        journal.check_restart()
        if journal.backup and _ask(journal, confirm, f'Проверка не пройдена. {failure}'):
            journal.check_restart()
            return rollback(backend, journal)
        raise
    backend.confirm(origin, files[origin])
    if data.get('proposal', {}).get('repair'):
        return Outcome('LINK_REPAIRED', after.root.revision, warnings, journal.backup)
    return Outcome('UPDATED' if journal.backup else 'CREATED', after.root.revision,
                   warnings, journal.backup)


def resume(backend, folder: Path, confirm) -> Outcome | None:
    """Run before command routing. Only None permits entry into a normal command."""
    journal = None
    path = journal_path(folder)
    try:
        # The normal path (including unrelated models) must not create a lock file.
        if not has_marker(folder):
            return None
        inspect_path(folder, directory=True)
        if inspect_path(path, missing=True) is None:
            return None
        with lock(folder):
            journal = pending(folder)
            if journal is None:
                return None
            journal.check_restart()
            backend.recovery_entry(journal.files)
            if journal.mode == 'create' and not journal.complete:
                if journal.phase != 'incomplete':
                    journal.isolate()
                return Outcome('INCOMPLETE', None, (f'Создание прервано. Проверьте {folder}.',
                                                    f'Журнал {journal.path}'), None)
            root, children = _original(journal)

            def check(role, value):
                _check_member(journal, root, children, role, value)

            if not journal.complete and journal.phase != 'restored':
                if not _ask(journal, confirm, 'Прервано сохранение комплекта.'):
                    return Outcome('CANCELLED', None, (f'Остался журнал {journal.path}.',), journal.backup)
            journal.check_restart()
            with backend.recovering(journal, check):
                journal.check_restart()
                result = (_completed(backend, journal, check, confirm) if journal.complete
                          else rollback(backend, journal))
            if result.code != 'RECOVERY_REQUIRED':
                journal.finish()
            return result
    except Exception as failure:
        if journal is not None:
            return unresolved(journal, failure)
        return Outcome('RECOVERY_REQUIRED', None,
                       (f'Не удалось проверить журнал {path}. {failure}',), None)
