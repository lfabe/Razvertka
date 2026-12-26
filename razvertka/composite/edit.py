"""One locked in-place kit change, with readback before either terminal result."""
from dataclasses import replace

from razvertka.catalog import application_catalog
from .files import require, writable
from .inspect import KitSnapshot, assert_fresh, capture, validate_change
from .journal import Journal, _stamp
from .model import KitError, Outcome
from .records import match
from .recovery import readback, rollback, unresolved


def _same(a, b):
    return a.keys() == b.keys() and all(
        v == b[k] if isinstance(v, str) else abs(v-b[k]) <= 1e-9 for k, v in a.items())


def _affected(before, layout):
    roles = set()
    catalog = application_catalog()
    for m in layout.members:
        old = before.children[m.role].record
        actual = before.measurements[m.role]
        element = catalog.get(m.key)
        params = element.prepare(dict(m.inputs))
        if (actual.changes or not _same(old.input, params.input)
                or not _same(old.seam, params.seam) or old.sheet != params.sheet
                or not element.matches(actual, params)):
            roles.add(m.role)
    return roles


def _foreign(original, after):
    def structure(items):
        return sorted((kind, name, excluded, tuple(map(tuple, parents)))
                      for kind, name, excluded, _, _, parents in items)

    warnings = []
    for role, operations in after.foreign.items():
        name = after.files[role].name
        require(structure(operations) == structure(original[role]),
                f'Изменился состав сторонних операций в {name}.', 'FOREIGN_CHANGED')
        for _, operation, excluded, valid, error, _ in operations:
            if not excluded and (not valid or error):
                warnings.append(f'{name} — {operation}, ошибка КОМПАСа {error}.')
    return tuple(warnings)


def _save(backend, journal, role, value, *, repairing=False):
    if repairing:
        backend.write(role, value, repairing=True)
    else:
        backend.write(role, value)
    journal.intent(role)
    backend.save_edit(role, journal.files[role], value)
    journal.saved(role)
    backend.retire(role, value)


def _apply(backend, before, layout, affected, journal):
    revision = before.root.revision + 1
    files = journal.files
    children = {}
    for m in layout.members:
        role = m.role
        old = before.children[role]
        journal.verify_edit()
        backend.open_edit(role, old)
        record = old.record
        if role in affected:
            record = backend.rebuild(m, old)
            require(record.instance == old.record.instance and record.features == old.record.features
                    and record.revision == old.record.revision + 1,
                    f'Изменились идентификаторы или ревизия {role}.', 'UNVERIFIED_MEMBER')
        children[role] = replace(old, revision=revision, record=record)
        _save(backend, journal, role, children[role])

    journal.verify_edit()
    backend.open_edit('root', before.root)
    links = backend.reposition(layout, files, before.root)
    root = replace(before.root, revision=revision, inputs=layout.inputs, links=links)
    match(root, children)
    require({l.role: l.occurrence for l in links} == {l.role: l.occurrence for l in before.root.links},
            'Изменились вхождения сборки.', 'UNVERIFIED_LINK')
    warnings = backend.verify_joints(layout)
    _save(backend, journal, 'root', root)
    after = readback(backend, journal, root, children, before._element)
    require(not after.conflicts and not after.changes and not after.moved(layout)
            and not _affected(after, layout), 'Не подтверждены размеры или положения.', 'UNVERIFIED_MEMBER')
    require(backend.verify_joints(layout) == warnings,
            'Не подтверждены стыки после открытия.', 'UNVERIFIED_JOINT')
    backend.confirm(before.origin, files[before.origin])
    return Outcome('UPDATED', revision, warnings + _foreign(before.foreign, after), journal.backup)


def edit(backend, before: KitSnapshot, inputs: dict) -> Outcome:
    layout = validate_change(before, inputs)
    affected = _affected(before, layout)
    require(before.origin == 'root' or affected <= {before.origin},
            'Сначала согласуйте соседние звенья в сборке.', 'SYNC_REQUIRED')
    def recheck():
        assert_fresh(before, capture(backend, before._element))
        if (affected or before.conflicts or before.changes or before.moved(layout)
                or not _same(before.root.inputs, layout.inputs)):
            return True
        try:
            backend.verify_joints(layout)
        finally:
            backend.confirm(before.origin, before.files[before.origin])
        return False

    return commit_change(backend, before, lambda j: _apply(backend, before, layout, affected, j),
                         recheck=recheck, proposal=dict(inputs=dict(layout.inputs), rebuilt=sorted(affected)))


def commit_change(backend, before, apply, *, recheck, proposal) -> Outcome:
    """Both geometrical and link-only changes retire, back up and recover the same files."""
    folder = before.files['root'].parent
    journal = result = None

    def finish():
        if journal and result.code in ('UPDATED', 'LINK_REPAIRED', 'RECOVERED'):
            journal.finish()

    try:
        with backend.exclusive(folder, on_success=finish):
            if not recheck():
                return Outcome('UNCHANGED', before.root.revision, (), None)
            files = dict(before.files)
            hashes = {r: state.sha256 for r, state in before.states.items()}
            backend.prepare_edit(files)
            try:
                for path in files.values():
                    writable(path, exclusive=True)
                snapshot = before.serializable()
                snapshot['proposal'] = proposal
                journal = Journal.begin(files, 'edit', snapshot, backup=before.backup,
                                        expected_hashes=hashes)
            except Exception:
                require(all(_stamp(p)['sha256'] == hashes[r] for r,p in files.items()),
                        'После закрытия изменились файлы. Проверьте комплект.', 'STALE_SNAPSHOT')
                backend.resume(files, before.origin, before.root, dict(before.children))
                raise
            try:
                result = apply(journal)
            except Exception as failure:
                recovered = rollback(backend, journal)
                result = replace(recovered, warnings=(str(failure), *recovered.warnings))
    except Exception as failure:
        if journal is None:
            if isinstance(failure, KitError):
                raise
            detail = getattr(failure, 'detail', '') or str(failure)
            raise KitError(getattr(failure, 'code', 'EDIT_FAILED'),
                           f'Не удалось подготовить комплект к изменению. {detail}') from failure
        if result and result.code == 'RECOVERY_REQUIRED':
            return replace(result, warnings=(*result.warnings, str(failure)))
        return unresolved(journal, failure)
    return result
