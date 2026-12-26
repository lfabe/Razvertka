"""Create one linked kit and publish success only after a complete CAD readback."""
from pathlib import Path
from uuid import uuid4

from .files import file_set, lock, require
from .journal import Journal
from .model import KitError
from .records import Child, Root, match


def _save(backend, journal, role, value):
    backend.write(role, value)
    journal.intent(role)
    backend.save(role, journal.files[role])
    journal.saved(role)
    backend.close(role)


def _build(backend, element, layout, journal, instance):
    files = journal.files
    children = {}
    for m in layout.members:
        backend.new(m.role)
        record = backend.build(m)
        child = Child(2, instance, files['root'].name, m.role, 1, record)
        children[m.role] = child
        _save(backend, journal, m.role, child)

    backend.new('root')
    links = backend.place(layout, files)
    root = Root(2, element.algorithm, element.key, instance, 1, layout.inputs, links)
    match(root, children)
    warnings = backend.verify_joints(layout)
    _save(backend, journal, 'root', root)

    journal.verify_created()
    actual = backend.reopen(files, 'root')
    require(actual == root, 'Изменилась запись сборки после открытия.', 'UNVERIFIED_LINK')
    for role, child in children.items():
        require(backend.source(role, files[role]) == child,
                f'Изменилось звено после открытия: {role}', 'UNVERIFIED_LINK')
    require(backend.verify_joints(layout) == warnings,
            'Изменились стыки после открытия.', 'UNVERIFIED_JOINT')
    backend.confirm('root', files['root'])
    return root, warnings


def create(backend, element, inputs: dict, parent: Path, name: str) -> Root:
    if parent is None:
        raise KitError('CANCELLED', 'Создание отменено.')
    require(isinstance(parent, Path), 'Выберите родительскую папку.')
    layout = element.prepare(inputs)
    files = file_set(parent, name, element.suffixes(layout.inputs))
    roles = [m.role for m in layout.members]
    require(layout.key == element.key and roles and len(roles) == len(files)-1
            and set(roles) == files.keys()-{'root'}, 'Неверный состав комплекта.', 'INVALID_INPUT')
    instance = str(uuid4())
    snapshot = dict(instance=instance, revision=1, origin='root', key=element.key,
                    algorithm=element.algorithm, inputs=dict(layout.inputs))
    journal = Journal.begin(files, 'create', snapshot)
    folder = journal.folder

    def finish():
        journal.verify_created(open_root=True)
        journal.finish()

    try:
        with backend.exclusive(folder, on_success=finish):
            root, warnings = _build(backend, element, layout, journal, instance)
    except Exception as failure:
        # The command lock has unwound. Do not overwrite another recovery attempt.
        try:
            with lock(folder):
                journal.isolate()
        except Exception as recovery:
            raise KitError('RECOVERY_REQUIRED',
                           f'Проверьте журнал в {folder}. {failure}. {recovery}') from recovery
        raise KitError('INCOMPLETE', f'Создание не завершено. Папка {folder}. {failure}',
                       getattr(failure, 'role', None)) from failure
    backend.warnings = warnings
    return root
