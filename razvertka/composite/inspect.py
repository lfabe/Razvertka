"""Read-only kit inspection and the pre-write checks shared by kit commands."""
from dataclasses import dataclass, field, fields, is_dataclass, replace
from pathlib import Path
import math
from types import MappingProxyType
from typing import Mapping

from .files import check_files, inspect_path, require
from .journal import _stamp, backup_path, pending
from .model import KitError, Layout
from .records import Child, Root, dump, match


def _freeze(values):
    return MappingProxyType(dict(values))


@dataclass(frozen=True)
class Conflict:
    reason: str
    values: Mapping

    def __post_init__(self):
        object.__setattr__(self, 'values', _freeze(self.values))


class DimensionConflict(KitError):
    def __init__(self, actual, conflicts):
        super().__init__('CONFLICT', ' '.join(c.reason for c in conflicts.values()))
        self.actual = actual
        self.conflicts = conflicts


@dataclass(frozen=True)
class DocumentState:
    sha256: str
    fingerprint: tuple
    unfolded: bool
    changed: bool
    read_only: bool
    live: tuple  # Binding generation and session-local references. Never persisted.


def _plain(value):
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return {f.name: _plain(getattr(value, f.name)) for f in fields(value) if f.name != 'live'}
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


@dataclass(frozen=True)
class KitSnapshot:
    root: Root
    children: Mapping
    measurements: Mapping
    placements: Mapping
    files: Mapping
    origin: str
    actual: Mapping
    conflicts: Mapping
    foreign: Mapping
    states: Mapping
    backup: Path = field(compare=False)
    _element: object = field(compare=False, repr=False)

    def serializable(self):
        """Stable input to Journal.begin and to post-reopen recovery verification."""
        return dict(instance=self.root.instance, revision=self.root.revision, origin=self.origin,
                    root=dump(self.root), children={r: dump(c) for r, c in self.children.items()},
                    measurements=_plain(self.measurements), placements=_plain(self.placements),
                    files=_plain(self.files), states=_plain(self.states), foreign=_plain(self.foreign))

    def moved(self, layout):
        return tuple(m.role for m in layout.members
                     if self._element.moved(self.placements[m.role].pose, m.pose, layout))

    @property
    def movements(self):
        if self.conflicts:
            return ()
        return self.moved(self._element.plan_change(dict(self.actual), self.measurements))

    @property
    def changes(self):
        return {k: (self.root.inputs[k], v) for k, v in self.actual.items()
                if (v != self.root.inputs[k] if isinstance(v, str)
                    else abs(v-self.root.inputs[k]) > .001)}


def _read(backend, element, origin, path, *, journal=None, repair=None):
    folder = path.parent
    if journal is None:
        require(pending(folder) is None, f'Есть незавершённая операция в {folder}.', 'RECOVERY_REQUIRED')
    else:
        journal._current()
        require(journal.files.get(origin) == path and (journal.mode == 'edit' or journal.complete),
                'Чужой журнал изменения.', 'RECOVERY_REQUIRED')
    first = backend.envelope(origin, path)
    dump(first)
    if origin == 'root':
        root_path, root = path, first
    else:
        require(isinstance(first, Child) and first.role == origin,
                'Не подтверждена исходная роль.', 'UNVERIFIED_LINK')
        root_path = folder/first.root_file
        require(journal is None or journal.files['root'] == root_path,
                'Подмена пути сборки.', 'UNVERIFIED_LINK')
        inspect_path(root_path)
        root = backend.envelope('root', root_path)
    require(isinstance(root, Root) and (element is None or
            (root.key, root.algorithm) == (element.key, element.algorithm)),
            'Не подтверждён тип сборки.', 'UNVERIFIED_LINK')
    dump(root)
    # Validate a proposed binding without altering the persisted envelopes in the snapshot.
    view = root
    if repair:
        from .repair import project, verify_break
        view = project(root, repair)
    files = {'root': root_path, **{l.role: folder/l.file for l in view.links}}
    require(journal is None or files == journal.files, 'Подмена состава комплекта.', 'UNVERIFIED_LINK')
    check_files(files)
    if repair and repair['kind'] == 'file':
        backend.check_file(root, repair['role'], files[repair['role']])
    require(files.get(origin) == path, 'Исходная вкладка не принадлежит комплекту.', 'UNVERIFIED_LINK')
    hashes = {r: _stamp(p)['sha256'] for r, p in files.items()}
    children = {l.role: backend.envelope(l.role, files[l.role]) for l in root.links}
    match(root, children)
    require(all(c.root_file.casefold() == root_path.name.casefold() for c in children.values())
            and (origin == 'root' or first == children[origin]),
            'Подмена файла комплекта.', 'UNVERIFIED_LINK')
    if repair:
        verify_break(backend, root, children, folder, repair)
    placements = backend.placements(view)
    require(placements.keys() == children.keys(), 'Неполный состав сборки.', 'UNVERIFIED_LINK')
    for link in view.links:
        r = link.role
        o = placements[r]
        require(o.fixed and Path(o.file) == files[r] and
                (o.role, o.key, o.instance, o.occurrence) == (r, link.key, link.instance, link.occurrence),
                f'Не подтверждено вхождение {r}.', 'UNVERIFIED_LINK')

    measurements, states, foreign = {}, {}, {}
    for r in files:
        if repair and (r == 'root' or r == repair['role']):
            projected = view if r == 'root' else project(children[r], repair)
            m, state, foreign[r] = backend.read_state(r, hashes[r], projected)
        else:
            m, state, foreign[r] = backend.read_state(r, hashes[r])
        require(not state.changed and not state.read_only and not state.unfolded,
                f'Сверните и сохраните документ {files[r].name}.', 'UNSAVED')
        states[r] = state
        if r != 'root':
            measurements[r] = replace(m, changes=_freeze(m.changes), errors=_freeze(m.errors))
    try:
        # Restoring an original set compares raw measurements including any conflicts.
        actual = element.recover(measurements, root.inputs['basis']) if element else {}
        conflicts = {}
    except DimensionConflict as exc:
        actual, conflicts = exc.actual, exc.conflicts
    require(all(_stamp(p)['sha256'] == hashes[r] for r, p in files.items()),
            'Файлы изменились при измерении.', 'STALE_SNAPSHOT')
    return KitSnapshot(root, _freeze(children), _freeze(measurements), _freeze(placements),
                       _freeze(files), origin, _freeze(actual), _freeze(conflicts),
                       _freeze(foreign), _freeze(states), backup_path(folder), element)


def capture(backend, element) -> KitSnapshot:
    with backend.inspecting() as (origin, path):
        return _read(backend, element, origin, path)


def validate_change(before: KitSnapshot, inputs: dict) -> Layout:
    """The command passes raw form data here before starting any transaction."""
    element = before._element
    allowed = element.editable_fields(before.origin, before.root.inputs)
    require(type(inputs) is dict, 'Ожидались параметры комплекта.', 'INVALID_INPUT')
    if before.origin == 'root':
        require(set(inputs) == set(allowed), 'Явно укажите все общие размеры.', 'INVALID_INPUT')
        return element.plan_change(inputs, before.measurements)

    require(not before.conflicts and not before.movements
            and not element.requires_sync(before.origin, before.measurements)
            and not (before.changes.keys()-set(allowed)),
            'Сначала согласуйте размеры и положения звеньев в сборке.', 'SYNC_REQUIRED')
    require(inputs.keys() in (set(allowed), before.actual.keys()),
            'В звене можно изменить только его шов.', 'FORBIDDEN')
    values = element.prepare({**before.actual, **inputs}).inputs
    # v24 can return 6.000000000000005 mm for a displayed 6 mm lap.
    # Ignore only numeric noise and never forward a locked value from the form.
    require(all(values[k] == v if isinstance(v, str) else abs(values[k]-v) <= 1e-9
                for k, v in before.actual.items() if k not in allowed),
            'В звене можно изменить только его шов.', 'FORBIDDEN')
    own = {k: values[k] for k in allowed}
    layout = element.plan_change({**before.actual, **own}, before.measurements)
    moved = before.moved(layout)
    if moved and getattr(element, 'seam_rotates_member', False):
        # A conical sheet starts at the seam. Its occurrence must turn
        # with the seam to leave both bevels fixed in the assembly.
        active = next(m for m in layout.members if m.role == before.origin)
        prior = before.placements[before.origin].pose
        require(moved == (before.origin,) and math.dist(active.pose.origin, prior.origin) <= 1e-8
                and math.dist(active.pose.z, prior.z) <= 1e-10,
                'Разрешён только поворот активного звена вокруг его оси.', 'SYNC_REQUIRED')
        return replace(layout, members=tuple(m if m.role == before.origin else
                        replace(m, pose=before.placements[m.role].pose) for m in layout.members))
    require(not moved, 'Сначала согласуйте положения звеньев в сборке.', 'SYNC_REQUIRED')
    # Seam-only edits cannot reposition a neighbour, even by an inverse
    # calculation's last digit. Retain the measured transforms exactly.
    return replace(layout, members=tuple(replace(m, pose=before.placements[m.role].pose)
                                         for m in layout.members))


def assert_fresh(before: KitSnapshot, current: KitSnapshot, *, reopened=False) -> None:
    same = (before.serializable() == current.serializable() if reopened else before == current)
    require(same, 'Комплект изменился. Перечитайте размеры.', 'STALE_SNAPSHOT')
