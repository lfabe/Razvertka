"""One STA and mutex per command, initially pinned to its originating window."""
from dataclasses import dataclass, replace
from threading import get_ident
from uuid import UUID

PART = 4      # ksDocumentPart
ASSEMBLY = 5  # ksDocumentAssembly


@dataclass(frozen=True)
class Launch:
    mode: str
    pid: int
    main_hwnd: int
    frame_hwnd: int
    nonce: UUID
    reference: int


class SessionError(RuntimeError):
    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code} {detail}" if detail else code)


class _Windows:
    def acquire(self, pid):
        import win32api
        import win32event
        import winerror

        # The handle itself is the lease. A crashed worker releases it automatically.
        mutex = win32event.CreateMutex(None, False, f"Local\\Razvertka.v24.{pid}")
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            mutex.Close()
            raise SessionError("BUSY")
        self.mutex = mutex
        self.initialized = False

    def attach(self):
        import pythoncom
        from ruled_lap_v24 import WindowsCom

        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        self.initialized = True
        return WindowsCom().attach()

    def owner(self, hwnd):
        from win32process import GetWindowThreadProcessId
        return GetWindowThreadProcessId(hwnd)[1]

    def identity(self, doc):
        import pythoncom
        return doc._oleobj_.QueryInterface(pythoncom.IID_IUnknown)

    def release(self):
        try:
            if self.initialized:
                import pythoncom
                pythoncom.CoUninitialize()
        finally:
            self.mutex.Close()


def _active_frame(doc):
    frames = doc.DocumentFrames
    active = []
    for i in range(frames.Count):
        frame = frames.Item(i)
        if frame.Active:
            active.append(frame.GetHWND())
    if len(active) != 1 or not active[0]:
        raise SessionError("DOCUMENT_CHANGED")
    return active[0]


class Session:
    """Use only on the STA thread that called connect. Never follow a new active tab."""

    def __init__(self, request, backend, *, interactive=False):
        self.request = request
        self._interactive = interactive
        self._thread = get_ident()
        self._kit_active = False
        self._backend = backend
        self._app = None
        self.document = None
        self.expected_path = None  # Optional file constraint for an explicitly selected trial.
        self._identity = None
        self._closed = False

    def _check_host(self):
        if self._closed:
            raise SessionError("SESSION_CLOSED")
        if self._thread != get_ident():
            raise SessionError("WRONG_THREAD")
        req = self.request
        if (self._app.MainWindowHandle != req.main_hwnd or
                self._backend.owner(req.main_hwnd) != req.pid):
            raise SessionError("WRONG_PROCESS")

    def _check(self, *, first=False, routing=False):
        self._check_host()
        req = self.request
        doc = self._app.ActiveDocument
        if doc is None:
            if req.frame_hwnd or req.reference or self._identity is not None:
                raise SessionError("DOCUMENT_CHANGED")
            if req.mode == "edit":
                raise SessionError("NO_DOCUMENT")
            return

        if (not req.reference or _active_frame(doc) != req.frame_hwnd or
                self._backend.owner(req.frame_hwnd) != req.pid or
                doc.Reference != req.reference):
            raise SessionError("DOCUMENT_CHANGED")

        identity = self._backend.identity(doc)
        if first:
            self.document = doc
            self._identity = identity
        elif self._identity != identity:
            raise SessionError("DOCUMENT_CHANGED")
        if req.mode == "edit":
            if doc.DocumentType != PART and not (
                    routing and self._interactive and doc.DocumentType == ASSEMBLY):
                raise SessionError("NOT_PART")
            if doc.ReadOnly:
                raise SessionError("READ_ONLY")

    def create_part(self):
        """Transfer the lease only to the fresh part returned by this Add call."""
        if self.request.mode != "create":
            raise SessionError("INVALID_REQUEST")
        self.assert_current()
        doc = self._app.Documents.Add(PART, True)
        if doc is None or doc.Reference == self.request.reference:
            raise SessionError("DOCUMENT_CHANGED")
        self.request = replace(self.request, mode="edit", frame_hwnd=_active_frame(doc),
                               reference=doc.Reference)
        self.document = doc
        self._identity = self._backend.identity(doc)
        self.assert_current()
        return doc

    def assert_current(self):
        if self._thread != get_ident():
            raise SessionError("WRONG_THREAD")
        if self._kit_active:
            raise SessionError("BUSY")
        try:
            self._check()
        except Exception:
            self.close()
            raise

    def close(self):
        if self._thread != get_ident():
            raise SessionError("WRONG_THREAD")
        if self._kit_active:
            raise SessionError("BUSY")
        if not self._closed:
            self._closed = True
            self.document = self._identity = self._app = None
            self._backend.release()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def connect(request: Launch, *, backend=None, interactive=False) -> Session:
    """Only an explicit interactive router may inspect an assembly at entry."""
    if request.mode not in ("create", "edit") or request.pid <= 0 or not request.main_hwnd:
        raise SessionError("INVALID_REQUEST")
    host = backend if backend is not None else _Windows()
    session = Session(request, host, interactive=interactive is True)
    host.acquire(request.pid)
    try:
        session._app = host.attach()
        ok, major, *_ = session._app.GetSystemVersion()
        if not ok or major != 24:
            raise SessionError("WRONG_VERSION")
        session._check(first=True, routing=True)
        return session
    except BaseException:
        session.close()
        raise
