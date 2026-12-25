"""CAD side of kit creation. Only KitSession owns the input lease and windows."""
from pathlib import Path

from razvertka.composite.files import check_files, inspect_path, require
from razvertka.composite.records import Root, match
from . import assembly
from .kit_session import Handle, KitSession
from .kit_storage import build_member, capture_member, read_envelope, write_envelope


class KitBackend:
    def __init__(self, session: KitSession):
        self.session = session
        self.warnings = ()

    def exclusive(self, folder, *, on_success):
        return self.session.exclusive(folder, on_success=on_success)

    def new(self, role: str) -> Handle:
        return self.session.create(role)

    def build(self, member):
        return build_member(self.session.activate(member.role), member, None)

    def write(self, role, value):
        h = self.session.activate(role)
        with h.borrow_input():
            write_envelope(h.document, value)

    def save(self, role: str, path: Path):
        h = self.session.activate(role)
        require(self.session._exclusive and h.expected_path is None and not h.document.PathName
                and path.parent == self.session._folder
                and path.suffix.casefold() == ('.a3d' if role == 'root' else '.m3d'),
                'Не подтверждён путь новой модели.')
        inspect_path(path.parent, directory=True)
        require(inspect_path(path, missing=True) is None, f'Имя уже занято: {path}', 'EXISTS')
        h.assert_current()
        h.document.SaveAs(str(path))
        saved = self.session.accept_created(h, path)
        if role != 'root':
            self.session.confirm_source(saved)

    def close(self, role):
        self.session.close(self.session.activate(role))

    def place(self, layout, files):
        return assembly.place(self.session.activate('root'), layout, files, None)

    def verify_joints(self, layout):
        return assembly.verify_joints(self.session.activate('root'), layout)

    def source(self, role, path):
        return self.session.source(role, path)

    def confirm(self, role, path):
        h = self.session.activate(role)
        require(h.expected_path == path and not h.document.Changed,
                f'Не подтверждён сохранённый документ {path}.', 'UNVERIFIED_LINK')
        h.assert_current()

    def reopen(self, files: dict, role: str) -> Root:
        """Reread closed documents through their original bindings. Leave the requested tab active."""
        kit = self.session
        require(check_files(files) == kit._folder and files == kit._closed_paths
                and role in files, 'Изменились пути документов комплекта.', 'UNVERIFIED_LINK')
        children = {}
        for key in files:
            if key == 'root':
                continue
            h = kit.reopen(key)
            child = kit.confirm_source(h)
            snap = capture_member(h, child)
            actual = snap.measurement
            require(actual.complete and not actual.unfolded and not actual.changes
                    and snap.element.matches(actual, snap.element.unpack(child.record)),
                    f'Не подтверждена геометрия звена {files[key].name}.', 'UNVERIFIED_MEMBER')
            children[key] = child
            kit.close(h)
        h = kit.reopen('root')
        root = read_envelope(h.document)
        match(root, children)
        assembly.inspect_assembly(h, root)
        if role != 'root':
            kit.reopen(role)
        self.confirm(role, files[role])
        return root
