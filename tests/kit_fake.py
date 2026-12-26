"""A disposable kit backend with schema-2 files, phase hooks and no COM."""
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.composite.files import lock
from razvertka.composite.journal import pending
from razvertka.composite.inspect import DocumentState
from razvertka.composite.model import KitError, Occurrence
from razvertka.composite.records import Link, dump, load
from razvertka.record import Record


def _measurement(key, values):
    if key=='shaped.polygon':
        from razvertka.elements.shaped_polygon.reader import Measurement
        return Measurement(**values,shift=0.)
    if key=='shaped.rect':
        from razvertka.elements.shaped_rect.reader import Measurement
        return Measurement(**values,shift=0.)
    if key=='cylinder.03':
        from razvertka.elements.cylinder_03.reader import Measurement
        return Measurement(**values,shift=0.)
    from razvertka.elements.cylinder_02.reader import Measurement
    return Measurement(**values)


class PowerLoss(BaseException):
    """Skip normal exception handling, like a terminated helper."""


class FakeBackend:
    def __init__(self, fail=None):
        self.fail = fail
        self.calls = []
        self.hooks = {}
        self.transform = {}
        self.saves = []
        self.active_role = None
        self.warnings = ()
        self.records = {}
        self.paths = {}
        self.measured = {}
        self.traces = {}
        self.foreign = {}
        self.identities = {}
        self.dirty = set()
        self.poses = {}
        self.rebuilt = []
        self.external = False
        self.crash = None

    def event(self, label):
        self.calls.append(label)
        if self.crash == label:
            raise PowerLoss()
        if label in self.hooks:
            self.hooks[label]()
        if self.fail in (label, f'{label}#{self.calls.count(label)}'):
            raise RuntimeError(f'Сбой {label}')

    @contextmanager
    def exclusive(self, folder, *, on_success):
        with lock(folder):
            self.event('exclusive')
            yield
            if self.fail == 'release':
                raise RuntimeError('Сбой возврата ввода')
            on_success()

    def new(self, role):
        self.event('new:'+role)
        assert self.active_role is None
        self.active_role = role

    def build(self, member):
        self.event('build:'+member.role)
        assert self.active_role == member.role
        element = application_catalog().get(member.key)
        p = element.prepare(dict(member.inputs))
        values = dict(member.inputs, errors={}, changes={}, unfolded=False)
        self.measured[member.role] = _measurement(member.key,values)
        self.poses[member.role] = member.pose
        return Record(str(uuid4()), p.input, p.seam, p.sheet,
                      {k: str(uuid4()) for k in element.role_types},
                      element=member.key, algorithm=element.algorithm)

    def write(self, role, value, *, repairing=False):
        self.event('write:'+role)
        assert role == self.active_role
        self.records[role] = value

    def save(self, role, path):
        self.event('save:'+role)
        assert self.active_role == role and pending(path.parent).phase == 'saving'
        with path.open('x', encoding='utf-8') as f:
            f.write(dump(self.records[role]))
        self.paths[role] = path
        self.identities[role] = len(self.identities)+1
        self.saves.append(role)
        self.event('written:'+role)

    def close(self, role):
        assert role == self.active_role and role in pending(self.paths[role].parent).saved_hashes
        self.active_role = None
        self.event('close:'+role)

    def place(self, layout, files):
        self.event('place')
        assert self.active_role == 'root'
        return tuple(Link(m.role, self.records[m.role].record.instance, m.key,
                          str(uuid4()), files[m.role].name, 1, m.pose) for m in layout.members)

    def verify_joints(self, layout):
        if 'root' in self.records:
            self.active_role = 'root'
        self.event('joints')
        assert self.active_role == 'root'
        return ('ступенька',)

    def reopen(self, files, role):
        self.event('reopen')
        assert self.active_role is None
        for key, path in files.items():
            self.event('read:'+key)
            value = load(path.read_text('utf-8'))
            self.records[key] = self.transform[key](value) if key in self.transform else value
        self.active_role = role
        return self.records['root']

    def source(self, role, path):
        assert self.paths[role] == path
        return self.records[role]

    def confirm(self, role, path):
        self.event('confirm:'+role)
        if role in self.records:
            self.active_role = role
        assert self.active_role == role and self.paths[role] == path

    def change(self, role, **updates):
        self.measured[role] = replace(self.measured[role], **updates)

    def extend_left(self, delta):
        self.change('left', H=self.measured['left'].H+delta)

    def displace(self, role):
        p = self.poses[role]
        self.poses[role] = replace(p, origin=p.point((10., 0., 0.)))

    @contextmanager
    def inspecting(self):
        origin = self.active_role
        try:
            yield origin, self.paths[origin]
        finally:
            self.active_role = origin

    def envelope(self, role, path):
        self.event('envelope:'+role)
        self.active_role = role
        return self.source(role, path)

    def placements(self, root):
        self.event('placements')
        return {l.role: Occurrence(l.role, l.instance, l.key, l.occurrence,
                                   str(self.paths[l.role]), self.poses[l.role], True)
                for l in root.links}

    def read_state(self, role, digest):
        self.event('measure:'+role)
        self.active_role = role
        m = self.measured.get(role)
        state = DocumentState(digest, self.traces.get(role, ()), bool(m and m.unfolded),
                              role in self.dirty, False, (self.identities[role],))
        return m, state, self.foreign.get(role, ())

    def prepare_edit(self, files):
        if self.external:
            raise KitError('BUSY', 'Есть внешний владелец')
        self.saved = (self.measured.copy(), self.poses.copy(), self.foreign.copy())
        self.active_role = None

    def open_edit(self, role, value):
        self.event('open:'+role)
        assert self.records[role] == value
        self.active_role = role

    def rebuild(self, member, old):
        self.rebuilt.append(member.role)
        candidate = self.build(member)
        return replace(candidate, instance=old.record.instance, features=old.record.features,
                       revision=old.record.revision+1)

    def reposition(self, layout, files, root):
        self.event('reposition')
        self.poses = {m.role: m.pose for m in layout.members}
        return tuple(replace(l, pose=self.poses[l.role], revision=self.records[l.role].record.revision)
                     for l in root.links)

    def save_edit(self, role, path, value):
        self.event('save:'+role)
        assert self.active_role == role and pending(path.parent).phase == 'saving'
        path.write_text(dump(value), encoding='utf-8')
        self.saves.append(role)
        self.event('written:'+role)

    def retire(self, role, value):
        self.close(role)

    def discard(self, files):
        self.event('discard')
        self.active_role = None

    def closed_envelope(self, role, path):
        self.event('closed_envelope:'+role)
        assert self.active_role is None and self.paths[role] == path
        return load(path.read_text('utf-8'))

    def resume(self, files, origin, root, children):
        journal = pending(files['root'].parent)
        if journal and journal.phase == 'restored' and hasattr(self, 'saved'):
            self.measured, self.poses, self.foreign = self.saved
        self.reopen(files, origin)
        if hasattr(self, 'entry'):
            self._measure_files()

    @classmethod
    def restart(cls, path):
        backend = cls()
        backend.entry = path
        return backend

    def _measure_files(self):
        for link in self.records['root'].links:
            r = link.role
            record = self.records[r].record
            values = dict(record.input, L=record.seam['width'], unfolded=False, changes={}, errors={})
            self.measured[r] = _measurement(record.element,values)
            self.poses[r] = link.pose
        self.identities = {k: str(uuid4()) for k in self.paths}

    def recovery_entry(self, files):
        if self.entry not in files.values() or self.dirty or self.external:
            raise KitError('BUSY', 'Не подтверждено окно')
        return next(r for r,p in files.items() if p == self.entry)

    @contextmanager
    def recovering(self, journal, check):
        role = self.recovery_entry(journal.files)
        check(role, load(self.entry.read_text('utf-8')))
        self.paths = journal.files
        yield
        self.event('release')

    def open_result(self, files, origin):
        self.reopen(files, origin)
        self._measure_files()
