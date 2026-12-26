"""CAD side of kit creation and inspection. KitSession owns the input lease and windows."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
from uuid import uuid4
from weakref import WeakKeyDictionary

from ruled_lap_v24 import WindowsCom, coords, model_objects
from razvertka.composite.files import check_files, inspect_path, require
from razvertka.composite.inspect import DocumentState
from razvertka.composite.journal import journal_path
from razvertka.composite.records import Child, Root, load, match
from razvertka.composite.model import KitError
from . import assembly, storage, tree
from .kit_session import Handle, KitSession
from .kit_storage import build_member, capture_member, read_envelope, selected_operation, write_envelope


def _sketch_trace(api, roles):
    """Include the entire cut outline, not only the slope used by the reader."""
    trace = []
    for role, obj in roles.items():
        if role != 'profile' and not role.endswith('Sketch'):
            continue
        feature = api.query(obj, 'IFeature7')
        for edge in model_objects(api, feature, 7, 'IEdge'):
            ends = ((), ()) if role == 'boreSketch' and edge.IsCircle else sorted(
                coords(edge.GetPoint(side)) for side in (True, False))
            arc = ()
            if edge.IsArc or (role == 'boreSketch' and edge.IsCircle):
                curve = edge.MathCurve
                arc = (*coords(curve.GetCentre()), curve.Radius, edge.GetLength(1))
            trace.append((role, tuple(round(v, 7) for v in (*ends[0], *ends[1], *arc))))
    return tuple(sorted(trace))


def _assembly_operations(api, doc, root):
    """Exclude the default origin and our occurrences. Keep actual constraints."""
    top = api.query(doc, 'IKompasDocument3D').TopPart
    ids = api.query(doc, 'IKompasDocument1')
    origin = api.query(top.DefaultObject(4), 'IModelObject').Reference
    own = {link.occurrence for link in root.links}
    feature = api.query(top, 'IFeature7')
    for obj in tree._items(feature.SubFeatures(0, True, True)):
        model = api.query(obj, 'IModelObject')
        if model.Reference == origin:
            continue
        if model.ModelObjectType == 143:  # o3d_mateConstraintGroup
            yield from tree._items(api.query(obj, 'IFeature7').SubFeatures(0, True, True))
        elif model.ModelObjectType != 104 or ids.GetObjectId(api.query(obj, 'IPart7'), top) not in own:
            yield obj


def _dependencies(api, objects):
    """Keep volatile COM references out of the persistent tree description."""
    stable, live = [], []
    for obj in objects:
        model = api.query(obj, 'IModelObject')
        feature = api.query(obj, 'IFeature7')
        parents = tree._items(api.query(obj, 'IModelObject1').Parents(1))
        parents = [api.query(p, 'IModelObject') for p in parents]
        stable.append((model.ModelObjectType, model.Name, feature.Excluded, feature.Valid,
                       feature.ObjectError, tuple(sorted((p.ModelObjectType, p.Name) for p in parents))))
        live.append((model.Reference, feature.UpdateStamp, tuple(sorted(p.Reference for p in parents))))
    return tuple(sorted(stable)), tuple(sorted(live))


class KitBackend:
    def __init__(self, session: KitSession):
        self.session = session
        self.warnings = ()
        self.notices = {}
        self._bindings = WeakKeyDictionary()

    @contextmanager
    def inspecting(self):
        """Pin the original window before following any links. Never save or close here."""
        kit = self.session
        kit._current()
        doc = kit._active.document if isinstance(kit._active, Handle) else kit.session.document
        require(doc is not None and doc.PathName and kit._read is not None,
                'Не подтверждён исходный документ.', 'UNVERIFIED_LINK')
        path = Path(doc.PathName)
        inspect_path(path)
        marker = journal_path(path.parent)
        require(inspect_path(marker, missing=True) is None,
                f'Сначала проверьте незавершённую операцию. Журнал {marker}', 'RECOVERY_REQUIRED')
        value = kit._read(doc)
        require(isinstance(value, (Child, Root)), 'Нет записи комплекта.', 'UNVERIFIED_LINK')
        origin = value.role if isinstance(value, Child) else 'root'
        if origin not in kit._handles:
            kit.bind(origin, doc, path)
        h = kit._handles[origin]
        h.assert_current()
        require(h.document is doc and h.expected_path == path and kit._records[origin] == value,
                'Исходная вкладка изменилась.', 'STALE_SNAPSHOT')
        with (nullcontext() if kit._exclusive else kit.exclusive(path.parent)):
            kit._check_windows(path.parent)
            try:
                yield origin, path
                kit._check_windows(path.parent)
            finally:
                kit.return_to(origin)

    def envelope(self, role, path):
        kit = self.session
        require(kit._exclusive and path.parent == kit._folder, 'Чужой каталог звена.')
        inspect_path(path)
        if role not in kit._handles:
            # An already open neighbour must pass exactly the same membership guards.
            docs = kit._app.Documents
            opened = [docs.Item(i) for i in range(docs.Count)]
            found = [doc for doc in opened if doc.PathName and Path(doc.PathName) == path]
            require(len(found) <= 1, 'Несколько окон с одним путём.', 'UNVERIFIED_LINK')
            if found:
                kit.bind(role, found[0], path)
            elif role in kit._closed_paths:
                kit.reopen(role)
            else:
                kit.open(role, path)
        h = kit.activate(role)
        require(h.expected_path == path and not h.document.Changed,
                f'Проверьте путь и сохраните {path.name}.', 'STALE_SNAPSHOT')
        value = kit._membership(h) if role == 'root' else kit.confirm_source(h)
        require(value == kit._records[role], 'Изменилась запись комплекта.', 'STALE_SNAPSHOT')
        return value

    def broken_ids(self, role, value):
        h = self.session.activate(role)
        top, ids = storage._model_context(h.document)
        keys = ({l.role:l.occurrence for l in value.links} if role == 'root'
                else value.record.features)
        missing = []
        for name, key in keys.items():
            try:
                raw = ids.FindObjectById(key, top)
            except WindowsCom().pc.com_error:
                raw = None
            if raw is None or ids.GetObjectId(raw, top) != key:
                missing.append(name)
        h.assert_current()
        return missing

    def choose(self, missing, prompt):
        """Expose the correct tree while selection is allowed. Restore the launch tab."""
        kit = self.session
        try:
            kit.activate(missing.role if missing.kind == 'operation' else 'root')
            if prompt(missing.reason + ' Затем нажмите ОК для проверки.') is not True:
                return None
            return self.selected(missing)
        finally:
            kit.return_to(missing.origin)

    def selected(self, missing):
        kit = self.session
        try:
            if missing.kind == 'operation':
                h = kit.activate(missing.role)
                return selected_operation(h, kit._records[missing.role], missing.feature)
            link = next(l for l in missing.root.links if l.role == missing.role)
            return assembly.selected_part(kit.activate('root'), link)
        except KitError:
            raise
        except Exception as exc:
            raise KitError('UNVERIFIED_LINK', f'Не подтверждён выбор. {exc}', missing.role) from exc

    def check_file(self, root, role, path):
        kit = self.session
        assembly.check_original(kit.activate('root'), root, role, path)
        kit._verified_file = (root, role, path)

    def placements(self, root):
        return assembly.inspect_assembly(self.session.activate('root'), root, stored=self.session._records['root'])

    def read_state(self, role, digest, projected=None):
        kit = self.session
        h = kit.activate(role)
        doc = h.document
        api = WindowsCom()
        if role == 'root':
            objects = _assembly_operations(api, doc, projected or kit._records[role])
            foreign, refs = _dependencies(api, objects)
            measured, fingerprint, unfolded = None, (), False
        else:
            snap = capture_member(h, kit.source(role, h.expected_path), projected=projected)
            t = snap.tree
            measured, unfolded = snap.measurement, t.unfolded
            foreign, dependencies = _dependencies(api, [f.obj for f in t.foreign])
            refs = (snap.roles, dependencies, tuple(sorted(
                (key, api.query(obj, 'IFeature7').UpdateStamp) for key, obj in t.roles.items())))
            fingerprint = (_sketch_trace(api, t.roles), tuple(sorted(t.types.items())),
                           tuple(sorted(t.parents.items())), tuple(sorted(t.excluded.items())),
                           tuple(sorted(t.node_counts.items())), snap.structure[-1])
        # Each Handle remains bound to one IUnknown by KitSession.assert_bound.
        # A reopened window receives a new token even if its HWND was reused.
        token = self._bindings.setdefault(h, uuid4().hex)
        h.assert_current()
        state = DocumentState(digest, fingerprint, unfolded, doc.Changed, doc.ReadOnly,
                              (token, h.frame_hwnd, h.reference, refs))
        return measured, state, foreign

    def exclusive(self, folder, *, on_success):
        self.notices.clear()
        return self.session.exclusive(folder, on_success=on_success)

    def new(self, role: str) -> Handle:
        return self.session.create(role)

    def build(self, member):
        return build_member(self.session.activate(member.role), member, None, notices=self.notices)

    def write(self, role, value, *, repairing=False):
        h = self.session.activate(role)
        with h.borrow_input():
            write_envelope(h.document, value, repairing=repairing)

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
        return assembly.verify_joints(self.session.activate('root'), layout) + tuple(self.notices.values())

    def source(self, role, path):
        return self.session.source(role, path)

    def confirm(self, role, path):
        h = self.session.activate(role)
        require(h.expected_path == path and not h.document.Changed,
                f'Не подтверждён сохранённый документ {path}.', 'UNVERIFIED_LINK')
        h.assert_current()

    def prepare_edit(self, files):
        kit = self.session
        kit._check_windows(kit._folder)
        require(kit._exclusive and kit._request.mode == 'edit'
                and {r: h.expected_path for r, h in kit._handles.items()} == files
                and all(h.document.DocumentFrames.Count == 1 for h in kit._handles.values()),
                'Проверьте вкладки и закройте дополнительные окна документов комплекта.', 'BUSY')
        kit.check_background(files)
        self.discard(files)

    def recovery_entry(self, files):
        """Identify the launch tab by path and COM binding, before parsing any records."""
        kit = self.session
        kit._current()
        require(kit._request.mode == 'edit' and not kit._handles and not kit._closed_paths,
                'Требуется новый сеанс восстановления.', 'BUSY')
        path = Path(kit.session.document.PathName)
        roles = {p: r for r, p in files.items()}
        require(path in roles, f'Документ {path} не входит в журнал.', 'UNVERIFIED_LINK')
        docs = kit._app.Documents
        for i in range(docs.Count):
            doc = docs.Item(i)
            if doc.PathName and Path(doc.PathName) in roles:
                require(not doc.Changed and not doc.ReadOnly and doc.DocumentFrames.Count == 1,
                        f'Проверьте правки, окно и доступ к {doc.PathName}.', 'BUSY')
        return roles[path]

    @contextmanager
    def recovering(self, journal, check):
        """A mixed revision can only be retired, never used in a normal edit."""
        kit = self.session
        files = journal.files
        entry = self.recovery_entry(files)
        first = kit.bind(entry, kit.session.document, files[entry])
        with kit.locked_input(journal.folder):
            roles = {p: r for r, p in files.items()}
            docs = kit._app.Documents
            for i in range(docs.Count):
                doc = docs.Item(i)
                role = roles.get(Path(doc.PathName)) if doc.PathName else None
                if role and kit._host.identity(doc) != first.identity:
                    # Ordinary registration would reject the expected mixed revisions.
                    # Pin the window, then check against the journal before any Close.
                    kit._register(role, doc, files[role], active=False, fresh=True)
            kit.check_background({r: files[r] for r in kit._handles})
            for role, h in kit._handles.items():
                require(not h.document.Changed and h.document.DocumentFrames.Count == 1,
                        f'Нельзя закрыть {files[role]}.', 'BUSY')
                check(role, kit._read(h.document))
            journal.check_restart()
            for role in sorted(kit._handles, key=lambda r: r != 'root'):
                h = kit.activate(role)
                record = kit._read(h.document)
                check(role, record)
                require(not h.document.Changed, f'Есть изменения в {files[role]}.', 'UNSAVED')
                kit._close_bound(h, record)
                # A retired revision must not participate in activation checks on
                # the remaining tabs, each of which has its own journal entry.
                del kit._records[role]
            require(docs.Count == len(kit._passive), 'Вкладки не закрыты.', 'BUSY')
            # Only declared, hash-verified paths may be opened by this new session.
            kit._closed_paths = files.copy()
            kit._records.clear()
            if not journal.complete:
                kit._records['root'] = load(journal.snapshot['root'])
            yield
        if kit._handles:
            kit._check_windows(journal.folder)

    def open_result(self, files, origin):
        kit = self.session
        require(kit._exclusive and files == kit._closed_paths and not kit._records,
                'Не подтверждён список файлов для проверки.', 'UNVERIFIED_LINK')
        kit.reopen(origin)

    def discard(self, files):
        kit = self.session
        require(kit._exclusive and kit._request.mode == 'edit' and
                {**kit._closed_paths, **{r: h.expected_path for r,h in kit._handles.items()}} == files,
                'Не подтверждены вкладки комплекта.', 'UNVERIFIED_LINK')
        if kit._mutation is not None:
            kit.retire_edit(kit._mutation)
        for role in sorted(kit._handles, key=lambda r: r != 'root'):
            self.close(role)
        require(kit._app.Documents.Count == len(kit._passive) and kit._closed_paths == files,
                'Остались открытые документы.', 'BUSY')

    def closed_envelope(self, role, path):
        """Check the saved file, independent of the window originally used to save it."""
        kit = self.session
        kit._transition()
        require(kit._exclusive and kit._request.mode == 'edit' and not kit._handles
                and kit._closed_paths.get(role) == path and kit._folder == path.parent
                and kit._app.Documents.Count == len(kit._passive),
                f'Не подтверждён закрытый документ {path}.', 'UNVERIFIED_LINK')
        inspect_path(path)
        doc = kit._app.Documents.Open(str(path), True, False)
        # A partial save has mixed revisions. The caller validates against the
        # journal, never against the currently registered homogeneous set.
        h = kit._register(role, doc, path, active=True, fresh=True)
        original = kit._records.copy()
        try:
            require(not doc.Changed and doc.DocumentFrames.Count == 1,
                    f'Не удалось проверить сохранённый файл {path}.', 'UNSAVED')
            return kit._read(doc)
        finally:
            h.assert_current()
            require(not doc.Changed and doc.DocumentFrames.Count == 1,
                    f'Проверьте правки в {path}.', 'UNSAVED')
            kit._close_bound(h, original.get(role))
            kit._records = original

    def open_edit(self, role, value):
        kit = self.session
        require(kit._records[role] == value, 'Изменилась запись звена.', 'UNVERIFIED_LINK')
        kit.begin_mutation(kit.reopen(role), value)

    def rebuild(self, member, old):
        h = self.session.activate(member.role)
        return build_member(h, member, capture_member(h, old), notices=self.notices)

    def reposition(self, layout, files, root):
        return assembly.place(self.session.activate('root'), layout, files, root)

    def save_edit(self, role, path, value):
        kit = self.session
        h = kit.activate(role)
        require(h is kit._mutation and h.expected_path == path and read_envelope(h.document) == value,
                'Не подтверждена запись перед сохранением.', 'UNVERIFIED_LINK')
        h.assert_current()
        h.document.Save()
        h.assert_current()
        require(not h.document.Changed and read_envelope(h.document) == value,
                f'Не подтверждено сохранение {path.name}.', 'SAVE_FAILED')

    def retire(self, role, value):
        kit = self.session
        h = kit.activate(role)
        require(not h.document.Changed and (role == 'root' or kit.confirm_source(h) == value),
                'Запись изменилась перед закрытием.', 'UNVERIFIED_LINK')
        kit.retire_edit(h)

    def resume(self, files, origin, root, children):
        kit = self.session
        match(root, children)
        require(kit._exclusive and not kit._handles and kit._closed_paths == files
                and kit._records['root'].instance == root.instance,
                'Не подтверждены файлы для повторного открытия.', 'UNVERIFIED_LINK')
        kit._sources.clear()
        kit._records = dict(children, root=root)
        kit.reopen(origin)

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
