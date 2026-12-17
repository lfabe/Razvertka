"""Document binding contract, without starting KOMPAS or importing pywin32."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from probes.v24 import worker
from razvertka.kompas_v24.session import Launch, SessionError, connect


class Document(SimpleNamespace):
    def __setattr__(self, key, value):
        self.writes.append((key, value))
        super().__setattr__(key, value)


def document(ref=30, hwnd=20, *, kind=4, readonly=False):
    frame = SimpleNamespace(Active=True, GetHWND=lambda: hwnd)
    return Document(Name="Конус.m3d", Reference=ref, DocumentType=kind, ReadOnly=readonly,
                    DocumentFrames=SimpleNamespace(Count=1, Item=lambda i: frame),
                    writes=[], identity=object())


class FakeHost:
    def __init__(self):
        self.calls = []
        self.original = document()
        self.busy = False
        self.pid = 123
        self.app = SimpleNamespace(MainWindowHandle=10, ActiveDocument=self.original,
                                   GetSystemVersion=lambda: (True, 24, 0, 7, 0))

    def acquire(self, pid):
        self.calls.append("lock")
        if self.busy:
            raise SessionError("BUSY")
        self.busy = True

    def attach(self):
        self.calls.append("attach")
        return self.app

    def owner(self, hwnd):
        self.calls.append("owner")
        return self.pid

    def identity(self, doc):
        self.calls.append("identity")
        return doc.identity

    def release(self):
        self.calls.append("release")
        self.busy = False


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.host = FakeHost()
        self.request = Launch("edit", 123, 10, 20, uuid4(), 30)

    def tearDown(self):
        self.assertFalse(self.host.busy)
        self.assertEqual(self.host.original.writes, [])
        if self.host.app.ActiveDocument is not None:
            self.assertEqual(self.host.app.ActiveDocument.writes, [])
        self.assertFalse(set(self.host.calls) - {"lock", "attach", "owner", "identity", "release"})

    def open(self, **changes):
        return connect(replace(self.request, **changes), backend=self.host)

    def reject(self, code, action):
        with self.assertRaises(SessionError) as error:
            action()
        self.assertEqual(error.exception.code, code)

    def test_wrong_process(self):
        self.host.pid = 456
        self.reject("WRONG_PROCESS", self.open)

    def test_wrong_main_window_or_version(self):
        self.reject("WRONG_PROCESS", lambda: self.open(main_hwnd=11))
        self.host.app.GetSystemVersion = lambda: (True, 23, 0, 0, 0)
        self.reject("WRONG_VERSION", self.open)

    def test_switched_tab(self):
        with self.open() as session:
            self.host.app.ActiveDocument = document(31, 21)
            self.reject("DOCUMENT_CHANGED", session.assert_current)

    def test_closed_and_reopened(self):
        with self.open() as session:
            self.host.app.ActiveDocument = document()
            self.reject("DOCUMENT_CHANGED", session.assert_current)

    def test_changed_before_attach(self):
        self.reject("DOCUMENT_CHANGED", lambda: self.open(reference=31))
        self.reject("DOCUMENT_CHANGED", lambda: self.open(frame_hwnd=21))

    def test_document_without_reference(self):
        self.host.app.ActiveDocument = document(ref=0)
        self.reject("DOCUMENT_CHANGED", lambda: self.open(reference=0))

    def test_worker_stops_on_switch_without_reconnecting(self):
        statuses = []

        def switch(_):
            self.host.app.ActiveDocument = document(31, 21)

        with patch.object(worker, "connect", lambda req: connect(req, backend=self.host)), \
                patch.object(worker.time, "sleep", switch):
            result = worker.diagnose(self.request, lambda status, *args: statuses.append(status),
                                     lambda message, error: None)
        self.assertEqual(result, 1)
        self.assertEqual(statuses, ["CONNECTED", "DOCUMENT_CHANGED"])
        self.assertEqual(self.host.calls.count("attach"), 1)
        self.assertEqual(self.host.calls.count("release"), 1)

    def test_busy(self):
        with self.open() as first:
            self.reject("BUSY", self.open)
            self.assertTrue(self.host.busy)
            first.assert_current()
        self.assertEqual(self.host.calls.count("release"), 1)

    def test_release_after_failure(self):
        self.host.app.ActiveDocument = document(readonly=True)
        self.reject("READ_ONLY", self.open)
        self.host.app.ActiveDocument = document()
        with self.open() as session:
            self.assertIs(session.document, self.host.app.ActiveDocument)
        session.close()
        self.reject("SESSION_CLOSED", session.assert_current)

    def test_assembly_and_readonly(self):
        self.host.app.ActiveDocument = document(kind=5)
        self.reject("NOT_PART", self.open)
        with self.open(mode="create") as session:
            session.assert_current()
        self.host.app.ActiveDocument = document()
        with self.open() as session:
            object.__setattr__(self.host.app.ActiveDocument, "ReadOnly", True)
            self.reject("READ_ONLY", session.assert_current)

    def test_no_document(self):
        self.host.app.ActiveDocument = None
        self.reject("DOCUMENT_CHANGED", self.open)
        self.reject("NO_DOCUMENT", lambda: self.open(frame_hwnd=0, reference=0))
        with self.open(mode="create", frame_hwnd=0, reference=0) as session:
            self.assertIsNone(session.document)
            self.host.app.ActiveDocument = document()
            self.reject("DOCUMENT_CHANGED", session.assert_current)

    def test_creation_pins_only_document_returned_by_add(self):
        new = document(31, 21)

        def add(kind, visible):
            self.assertEqual((kind, visible), (4, True))
            self.host.app.ActiveDocument = new
            return new

        self.host.app.Documents = SimpleNamespace(Add=add)
        with self.open() as edit:
            self.reject("INVALID_REQUEST", edit.create_part)
        with self.open(mode="create") as session:
            self.assertIs(session.create_part(), new)
            session.assert_current()
            self.host.app.ActiveDocument = self.host.original
            self.reject("DOCUMENT_CHANGED", session.assert_current)

    def test_add_followed_by_switch_does_not_adopt_active(self):
        self.host.app.Documents = SimpleNamespace(Add=lambda *args: document(31, 21))
        with self.open(mode="create") as session:
            self.reject("DOCUMENT_CHANGED", session.create_part)

    def test_ambiguous_frame(self):
        self.host.app.ActiveDocument.DocumentFrames.Count = 2
        self.reject("DOCUMENT_CHANGED", self.open)
