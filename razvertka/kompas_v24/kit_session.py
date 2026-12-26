"""Borrow the command STA. Never infer the intended member from the active tab."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from razvertka.composite.files import inspect_path, lock
from razvertka.composite.journal import _stamp
from razvertka.composite.model import KitError
from razvertka.composite.records import Child, Root, dump
from . import update
from .session import ASSEMBLY, PART, Session, SessionError, _active_frame


def _require(ok, code="DOCUMENT_CHANGED"):
    if not ok:
        raise SessionError(code)


def _kind(role):
    _require(type(role) is str and role and role == role.strip(), "INVALID_REQUEST")
    return ASSEMBLY if role == 'root' else PART


def _require_saved(documents):
    names = [str(d.PathName) for d in documents if d.Changed]
    if names:
        raise SessionError('UNSAVED', 'Сохраните изменённые документы вручную и повторите команду.\n'
                           + '\n'.join(names))


def _ready(doc):
    api = update.WindowsCom()
    native = api.query(doc, "IKompasDocument3D")
    _require(not native.UndoContainer and native.EnableUndo
             and not api.query(doc, "IKompasDocument1").IsActiveProcessRunning, "BUSY")


def _path(doc):
    return Path(doc.PathName) if doc.PathName else None


@dataclass(frozen=True, eq=False)
class Handle:
    owner: "KitSession"
    role: str
    document: object
    expected_path: Path | None
    frame_hwnd: int
    reference: int
    identity: object

    def assert_current(self):
        self.owner.assert_bound(self)

    @property
    def recovery_unverified(self):
        return self.owner.recovery_unverified

    @contextmanager
    def borrow_input(self):
        self.assert_current()
        _require(self.owner._exclusive and not self.owner._editing and
                 not self.recovery_unverified, "BUSY")
        _ready(self.document)
        self.owner._editing = True
        try:
            yield
            self.assert_current()
        finally:
            self.owner._editing = False


_ENTRY = object()


class KitSession:
    """An existing command owns COM until its outer context exits.

    read_envelope is supplied by kit storage. Without it only an initial part
    can be pinned for inspection, never admitted to an edit transaction.
    """

    def __init__(self, session: Session, *, read_envelope=None):
        session._check(routing=True)
        self.session = session
        self._app = session._app
        self._host = session._backend
        self._request = session.request
        self._read = read_envelope
        self._handles = {}
        self._records = {}
        self._sources = {}
        self._verified_file = None
        self.pending_placement = None
        self._closed_paths = {}
        self._active = _ENTRY
        self._mutation = None
        self._passive = ()
        self._revealed = None
        self._folder = None
        self._exclusive = self._editing = self.recovery_unverified = False

    def _host_check(self):
        self.session._check_host()
        _require(self.session.request == self._request and self.session._app is self._app)
        if self._exclusive:
            _require(not self._app.EnableTaskAccess, "BUSY")

    def _check_doc(self, h, *, active):
        doc = h.document
        _require(doc.Reference == h.reference and h.reference and
                 doc.DocumentType == _kind(h.role) and _path(doc) == h.expected_path and
                 self._host.identity(doc) == h.identity)
        _require(not doc.ReadOnly, "READ_ONLY")
        _require(doc.Application.MainWindowHandle == self._request.main_hwnd and
                 self._host.owner(h.frame_hwnd) == self._request.pid, "WRONG_PROCESS")
        frames = doc.DocumentFrames
        matches = [f for f in (frames.Item(i) for i in range(frames.Count))
                   if f.GetHWND() == h.frame_hwnd]
        _require(len(matches) == 1)
        if active:
            current = self._app.ActiveDocument
            _require(current is not None and current.Reference == h.reference and
                     self._host.identity(current) == h.identity and
                     _active_frame(current) == h.frame_hwnd)
        return matches[0]

    def _current(self):
        self._host_check()
        if self._active is _ENTRY:
            self.session._check(routing=True)
        elif self._active is None:
            doc = self._app.ActiveDocument
            if self._revealed is None:
                _require(doc is None)
            else:
                _require(self._exclusive and doc is not None
                         and self._window_key(doc, active=True) == self._revealed)
        else:
            self._check_doc(self._active, active=True)

    def assert_bound(self, handle: Handle) -> None:
        self._host_check()
        _require(handle is self._active and self._handles.get(handle.role) is handle)
        self._check_doc(handle, active=True)

    def _membership(self, h):
        """Compare stable record identity across windows. Never use a name as proof."""
        _require(self._read is not None and h.expected_path is not None, "UNVERIFIED_LINK")
        value = self._read(h.document)
        _require(isinstance(value, Root if h.role == 'root' else Child), "UNVERIFIED_LINK")
        dump(value)  # Strict schema, placement, UUID and nested adapter validation.
        if isinstance(value, Child):
            _require(value.role == h.role, "UNVERIFIED_LINK")
        old = self._records.get(h.role)
        if old is not None:
            if isinstance(value, Root):
                _require(old.instance == value.instance, "UNVERIFIED_LINK")
            else:
                _require(old.parent == value.parent and old.record.instance == value.record.instance
                         and old.record.element == value.record.element, "UNVERIFIED_LINK")
        records = dict(self._records)
        records[h.role] = value
        root = records.get('root')
        children = [v for v in records.values() if isinstance(v, Child)]
        _require(len({v.revision for v in records.values()}) == 1 and
                 len({c.parent for c in children}) <= 1 and
                 len({c.root_file.casefold() for c in children}) <= 1 and
                 len({c.record.instance for c in children}) == len(children), "UNVERIFIED_LINK")
        if root:
            links = {link.role: link for link in root.links}
            for c in children:
                link = links.get(c.role)
                record = c.record
                _require(link is not None and c.parent == root.instance and
                         link.instance == record.instance and link.key == record.element and
                         link.revision == record.revision,
                         "UNVERIFIED_LINK")
            for role, handle in {**self._handles, h.role: h}.items():
                if role == 'root':
                    _require(all(c.root_file.casefold() == handle.expected_path.name.casefold()
                                 for c in children), "UNVERIFIED_LINK")
                elif role in records:
                    _require(self.member_path(root, role, handle.expected_path.parent) == handle.expected_path,
                             "UNVERIFIED_LINK")
        return value

    def member_path(self, root, role, folder):
        link = next((l for l in root.links if l.role == role), None)
        _require(link is not None, "UNVERIFIED_LINK")
        if self._verified_file and self._verified_file[:2] == (root, role):
            _require(inspect_path(folder/link.file, missing=True) is None, "UNVERIFIED_LINK")
            return self._verified_file[2]
        return folder/link.file

    def _register(self, role, doc, path, *, active, fresh=False):
        self._host_check()
        _require(doc is not None and role not in self._handles and not self._editing)
        frame = _active_frame(doc) if active else self._inactive_frame(doc)
        h = Handle(self, role, doc, path, frame, doc.Reference, self._host.identity(doc))
        self._check_doc(h, active=active)
        _ready(doc)
        if path is not None:
            _require(path.is_absolute() and '..' not in path.parts and
                     path.suffix.casefold() == ('.a3d' if role == 'root' else '.m3d') and
                     (self._folder is None or path.parent == self._folder))
        for other in self._handles.values():
            _require(other.identity != h.identity and other.reference != h.reference and
                     other.frame_hwnd != frame and (path is None or path != other.expected_path))
        record = None
        if not fresh:
            if self._exclusive:
                _require_saved((doc,))
            if self._read is None:
                _require(active and role != 'root' and self._active is _ENTRY, "UNVERIFIED_LINK")
            else:
                record = self._membership(h)
        if not active:
            self._current()
        self._check_doc(h, active=active)
        if record is not None:
            self._records[role] = record
        if path is not None:
            self._folder = path.parent
        self._handles[role] = h
        if active:
            self._active = h
        return h

    @staticmethod
    def _inactive_frame(doc):
        frames = doc.DocumentFrames
        _require(frames.Count == 1)
        hwnd = frames.Item(0).GetHWND()
        _require(hwnd)
        return hwnd

    def bind(self, role: str, doc, path: Path | None) -> Handle:
        """Pin the originating window or a known, already open inactive document."""
        self._current()
        _require(role not in self._records and doc is not None and self._request.mode == 'edit')
        active = self._active is _ENTRY and self._host.identity(doc) == self.session._identity
        _require(active or self._active is not _ENTRY)
        return self._register(role, doc, path, active=active)

    def _transition(self):
        self._current()
        _require(not self._editing, "BUSY")
        if isinstance(self._active, Handle):
            _ready(self._active.document)

    def activate(self, role: str) -> Handle:
        self._transition()
        h = self._handles.get(role)
        _require(h is not None)
        if h is not self._active:
            frame = self._check_doc(h, active=False)
            _ready(h.document)
            if role in self._records:
                _require(self._membership(h) == self._records[role], "UNVERIFIED_LINK")
            self._current()
            frame.Active = True
            self._check_doc(h, active=True)
            self._active = h
        return h

    def return_to(self, role: str) -> None:
        self.activate(role)

    def open(self, role: str, path: Path) -> Handle:
        """Follow a declared link only. The returned COM document must also pass membership."""
        self._transition()
        _require(self._exclusive and self._records and role not in self._records,
                 "UNVERIFIED_LINK")
        if role == 'root':
            name = next(iter(self._records.values())).root_file
        else:
            root = self._records.get('root')
            _require(root is not None, "UNVERIFIED_LINK")
            name = self.member_path(root, role, self._folder).name
        _require(name and path == self._folder/name, "UNVERIFIED_LINK")
        inspect_path(path)
        doc = self._app.Documents.Open(str(path), True, False)
        return self._register(role, doc, path, active=True)

    def create(self, role: str) -> Handle:
        self._transition()
        _require(self._exclusive and self._request.mode == 'create' and
                 role not in self._handles and role not in self._records, "INVALID_REQUEST")
        doc = self._app.Documents.Add(_kind(role), True)
        _require(doc is not None and doc.Reference != self._request.reference)
        return self._register(role, doc, None, active=True, fresh=True)

    def accept_created(self, h: Handle, path: Path) -> Handle:
        """Replace a new binding only after its first SaveAs in the locked folder."""
        self._host_check()
        _require(self._exclusive and not self._editing and self._request.mode == 'create'
                 and h is self._active and h is self._handles.get(h.role)
                 and h.expected_path is None and path.parent == self._folder
                 and path.suffix.casefold() == ('.a3d' if h.role == 'root' else '.m3d')
                 and path not in self._closed_paths.values()
                 and all(x.expected_path != path for x in self._handles.values()))
        inspect_path(path)
        saved = replace(h, expected_path=path)
        self._check_doc(saved, active=True)
        value = self._membership(saved)
        _require(not h.document.Changed, 'UNSAVED')
        self._check_doc(saved, active=True)
        self._records[h.role] = value
        self._handles[h.role] = self._active = saved
        return saved

    def confirm_source(self, h: Handle):
        """Read the child in its own window. v24 exposes no storage on the occurrence."""
        h.assert_current()
        path = h.expected_path
        _require(h.owner is self and path and path.parent == self._folder and not h.document.Changed)
        stamp = _stamp(path)
        child = self._read(h.document)
        _require(isinstance(child, Child) and child.role == h.role and not h.document.Changed
                 and _stamp(path) == stamp, 'UNVERIFIED_LINK')
        h.assert_current()
        self._sources[h.role] = (path, stamp, child)
        return child

    def source(self, role, path):
        saved = self._sources.get(role)
        if not saved or saved[0] != path or saved[1] != _stamp(path):
            raise KitError('UNVERIFIED_LINK', 'Не подтверждён файл звена.', role)
        h = self._handles.get(role)
        if h is not None:
            self._check_doc(h, active=h is self._active)
            _require(h.expected_path == path and not h.document.Changed
                     and self._read(h.document) == saved[2], 'UNVERIFIED_LINK')
        return saved[2]

    def close(self, handle: Handle) -> None:
        """Retire only the verified clean window. Never close the tab selected by CAD next."""
        self._transition()
        self.assert_bound(handle)
        _require(self._exclusive and handle.role in self._records, "UNVERIFIED_LINK")
        record = self._membership(handle)
        _require_saved((handle.document,))
        self._close_bound(handle, record)

    def begin_mutation(self, h, expected):
        """Only one freshly reopened, clean kit document can become discardable."""
        self.assert_bound(h)
        _require(self._exclusive and self._request.mode == 'edit' and self._mutation is None
                 and len(self._handles) == 1 and not h.document.Changed
                 and self._membership(h) == self._records[h.role] == expected, 'UNVERIFIED_LINK')
        self._mutation = h

    def _window_key(self, doc, *, active):
        frame = _active_frame(doc) if active else self._inactive_frame(doc)
        _require(self._host.owner(frame) == self._request.pid, "WRONG_PROCESS")
        return (self._host.identity(doc), doc.Reference, doc.DocumentType, _path(doc), frame)

    def check_background(self, files):
        """CAD may reveal another tab on close. Pin it without adopting or activating it."""
        self._current()
        _require(self._exclusive and self._request.mode == 'edit')
        docs = self._app.Documents
        others = []
        if docs.Count != len(files):
            for i in range(docs.Count):
                doc = docs.Item(i)
                if any(self._host.identity(doc) == h.identity for h in self._handles.values()):
                    continue
                if doc.DocumentType == ASSEMBLY or _path(doc) in files.values():
                    raise KitError('BUSY', 'Закройте другие сборки и копии документов комплекта.')
                others.append(self._window_key(doc, active=False))
        _require(docs.Count == len(files)+len(others), 'DOCUMENT_CHANGED')
        self._passive = tuple(others)

    def retire_edit(self, h):
        self._transition()
        self.assert_bound(h)
        _require(self._exclusive and h is self._mutation, 'UNVERIFIED_LINK')
        # Keep the original, homogeneous revision for opening the remaining originals.
        # The next revision is adopted together only after all saves have succeeded.
        self._close_bound(h, self._records[h.role])
        self._mutation = None

    def _close_bound(self, handle, record):
        self.assert_bound(handle)
        _require(handle.document.Close(0))  # kdDoNotSaveChanges
        self._records[handle.role] = record
        self._closed_paths[handle.role] = handle.expected_path
        if handle.role == 'root':
            self.pending_placement = None
        del self._handles[handle.role]
        self._active = None
        self._revealed = None
        self._host_check()
        current = self._app.ActiveDocument
        if current is not None:
            identity = self._host.identity(current)
            target = next((h for h in self._handles.values() if h.identity == identity), None)
            if target is None and self._passive:
                key = self._window_key(current, active=True)
                _require(key in self._passive)
                self._revealed = key
                return
            if target is None and self._request.mode == 'create' and not self._handles:
                # Closing the only kit tab can reveal the original, unrelated tab.
                # Validate its original frame and identity without adopting it.
                self.session._check(routing=True)
                self._active = _ENTRY
                return
            _require(target is not None)
            self._check_doc(target, active=True)
            self._active = target

    def reopen(self, role: str) -> Handle:
        """Only the exact path closed by this command can replace a retired binding."""
        self._transition()
        _require(self._exclusive and role in self._closed_paths, "INVALID_REQUEST")
        path = self._closed_paths[role]
        inspect_path(path)
        doc = self._app.Documents.Open(str(path), True, False)
        handle = self._register(role, doc, path, active=True)
        del self._closed_paths[role]
        return handle

    def _check_windows(self, folder):
        self._current()
        _require(self._folder is None or self._folder == folder)
        if self._request.mode == 'edit':
            _require(isinstance(self._active, Handle), "UNVERIFIED_LINK")
        _require_saved(h.document for h in self._handles.values())
        for h in self._handles.values():
            self._check_doc(h, active=h is self._active)
            _ready(h.document)
            _require(self._membership(h) == self._records.get(h.role), "UNVERIFIED_LINK")
            _require_saved((h.document,))
        self._current()

    @contextmanager
    def exclusive(self, folder: Path, *, on_success=None):
        with lock(folder):
            with self.locked_input(folder):
                yield
            if on_success is not None:
                # A failed input restore must leave the journal available to recovery.
                self._check_windows(folder)
                on_success()

    @contextmanager
    def locked_input(self, folder: Path):
        """The caller holds files.lock, including during recovery before normal routing."""
        self._host_check()
        _require(not self.session._kit_active and not self.recovery_unverified and
                 self._app.EnableTaskAccess, "BUSY")
        self._check_windows(folder)
        self._folder = folder
        self.session._kit_active = True
        try:
            with update.exclusive_input(self, self._app):
                self._exclusive = True
                self._check_windows(folder)
                yield
                self._current()
        finally:
            self._mutation = None
            self._passive = ()
            self._revealed = None
            self._exclusive = False
            self.session._kit_active = False
