"""A disposable kit backend with schema-2 files, phase hooks and no COM."""
from contextlib import contextmanager
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.composite.files import lock
from razvertka.composite.journal import pending
from razvertka.composite.records import Link, dump, load
from razvertka.record import Record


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

    def event(self, label):
        self.calls.append(label)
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
        return Record(str(uuid4()), p.input, p.seam, p.sheet,
                      {k: str(uuid4()) for k in element.role_types},
                      element=member.key, algorithm=element.algorithm)

    def write(self, role, value):
        self.event('write:'+role)
        assert role == self.active_role
        self.records[role] = value

    def save(self, role, path):
        self.event('save:'+role)
        assert self.active_role == role and pending(path.parent).phase == 'saving'
        with path.open('x', encoding='utf-8') as f:
            f.write(dump(self.records[role]))
        self.paths[role] = path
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
        assert self.active_role == role and self.paths[role] == path
