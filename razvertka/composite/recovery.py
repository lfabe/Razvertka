"""Reopen verified bytes and compare the full original, including pre-existing errors."""
from .files import require
from .inspect import _read
from .journal import Journal
from .model import Outcome
from .records import load, match


def unresolved(journal, failure):
    return Outcome('RECOVERY_REQUIRED', None,
                   (f'Восстановление не подтверждено. {failure}',
                    f'Журнал {journal.path}', f'Резерв {journal.backup}'), journal.backup)


def readback(backend, journal, root, children, element=None):
    match(root, children)
    origin = journal.snapshot['origin']
    journal.verify_edit()
    backend.resume(journal.files, origin, root, children)
    try:
        result = _read(backend, element, origin, journal.files[origin], journal=journal)
        require(result.root == root and result.children == children,
                'После открытия изменились записи комплекта.', 'UNVERIFIED_LINK')
        return result
    finally:
        backend.confirm(origin, journal.files[origin])


def rollback(backend, journal: Journal) -> Outcome:
    """Called under the same lock. Only the owner releases input and finishes the journal."""
    try:
        snapshot = journal.snapshot
        root = load(snapshot['root'])
        children = {r: load(v) for r, v in snapshot['children'].items()}
        match(root, children)
        backend.discard(journal.files)
        journal.restore_files()
        restored = readback(backend, journal, root, children)
        require(restored.serializable() == snapshot,
                'Файлы восстановлены, но исходная модель не подтверждена.', 'RECOVERY_REQUIRED')
        journal.verify_edit()
        return Outcome('RECOVERED', root.revision, (), journal.backup)
    except Exception as failure:
        return unresolved(journal, failure)
