from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from razvertka.kompas_v24 import storage
from razvertka.record import RecordError, encode
from probes.v24 import fixture, worker
from tests.test_record import sample


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.revision = None
        lookup = patch.object(storage, "_revision_variable", side_effect=lambda part: self.revision)
        lookup.start()
        self.addCleanup(lookup.stop)
        self.mgr = Mock()
        self.mgr.Item.return_value = None
        self.doc = SimpleNamespace(UserDataStoragesMng=self.mgr, ReadOnly=False, DocumentType=4)
        self.part = Mock()
        self.ids = Mock()
        self.ids.FindObjectById.side_effect = lambda key, parent: key
        self.ids.GetObjectId.side_effect = lambda obj, parent: obj
        context = patch.object(storage, "_context", return_value=(self.part, self.ids))
        context.start()
        self.addCleanup(context.stop)

    def test_read_does_not_create(self):
        self.assertIsNone(storage.read_record(self.doc))
        self.mgr.Add.assert_not_called()
        group = self.mgr.Item.return_value = Mock()
        group.Item.return_value = None
        self.assertIsNone(storage.read_record(self.doc))
        group.Add.assert_not_called()

    def test_missing_link(self):
        self.ids.FindObjectById.side_effect = lambda key, parent: None
        with self.assertRaises(storage.StorageError):
            storage.resolve_roles(self.doc, sample())
        self.mgr.Add.assert_not_called()

    def test_find_failure_identifies_role_without_writing(self):
        record = sample()
        def lookup(key, parent):
            if key == record.features["cut"]:
                raise RuntimeError("FindObjectById refused malformed ID")
            return key
        self.ids.FindObjectById.side_effect = lookup
        with self.assertRaises(storage.MissingLink) as failure:
            storage.resolve_roles(self.doc, record)
        self.assertEqual(failure.exception.role, "cut")
        self.mgr.Add.assert_not_called()

    def test_parent(self):
        record = sample()
        self.assertEqual(storage.resolve_roles(self.doc, record), record.features)
        for args, _ in self.ids.FindObjectById.call_args_list:
            self.assertIs(args[1], self.part)

    def test_first_revision_must_be_one(self):
        with self.assertRaises(storage.StorageError):
            storage.write_record(self.doc, replace(sample(), revision=3))
        self.mgr.Add.assert_not_called()

    def test_write_and_verify(self):
        record = sample()
        group, store = Mock(), Mock()
        self.mgr.Item.side_effect = [None, group]
        self.mgr.Add.return_value = group
        group.Item.return_value = store
        group.Add.return_value = store
        store.AddObject.return_value = 0
        store.GetObject.return_value = ("record", encode(record), 0)
        storage.write_record(self.doc, record)
        self.mgr.Add.assert_called_once_with(self.part)
        group.Add.assert_called_once_with("Razvertka")
        store.AddObject.assert_called_once_with("", encode(record), "record")

    def test_update_checks_revision_and_readback(self):
        record = sample()
        updated = replace(record, revision=2)
        store = self.mgr.Item.return_value = Mock()
        store.Item.return_value = store
        store.GetObject.return_value = ("record", encode(record), 0)
        for refused in (record, replace(sample(), revision=2), replace(record, revision=3)):
            with self.assertRaises(storage.StorageError):
                storage.write_record(self.doc, refused)
        store.SetObject.assert_not_called()
        with self.assertRaises(storage.StorageError):
            storage.write_record(self.doc, updated)
        def add(name, value, note):
            self.revision = SimpleNamespace(Value=value, Note=note)
            return self.revision
        self.part.AddVariable.side_effect = add
        storage.write_record(self.doc, updated)
        self.assertEqual(storage.read_record(self.doc), updated)
        third = replace(updated, revision=3)
        storage.write_record(self.doc, third)
        self.assertEqual(storage.read_record(self.doc), third)
        store.SetObject.assert_not_called()
        self.revision = None
        self.assertEqual(storage.read_record(self.doc), record)

    def test_unrelated_or_damaged_variable_cannot_override_or_be_overwritten(self):
        record = sample()
        self.mgr.Item.return_value = Mock()
        store = self.mgr.Item.return_value.Item.return_value
        store.GetObject.return_value = ("record", encode(record), 0)
        for raw in ("not JSON", encode(replace(sample(), revision=2)), encode(record)):
            self.revision = SimpleNamespace(Value=2, Note=raw)
            with self.assertRaises((RecordError, storage.StorageError)):
                storage.write_record(self.doc, replace(record, revision=2))
            self.assertEqual(self.revision.Note, raw)
        store.SetObject.assert_not_called()

    def test_corrupt_storage_never_overwritten(self):
        group = self.mgr.Item.return_value = Mock()
        store = group.Item.return_value
        store.GetObject.return_value = ("record", "{", 0)
        with self.assertRaises(RecordError):
            storage.write_record(self.doc, sample())
        store.SetObject.assert_not_called()
        group.Add.assert_not_called()

    def test_no_write_if_readonly_or_unresolved(self):
        self.doc.ReadOnly = True
        with self.assertRaises(storage.StorageError):
            storage.write_record(self.doc, sample())
        self.doc.ReadOnly = False
        self.ids.GetObjectId.side_effect = lambda obj, parent: "wrong"
        with self.assertRaises(storage.StorageError):
            storage.write_record(self.doc, sample())
        self.mgr.Add.assert_not_called()


class ProbeTests(unittest.TestCase):
    def test_negative_case_requires_document_marker(self):
        with TemporaryDirectory() as tmp, patch.object(storage, "read_record") as read:
            root = Path(tmp)
            nonce = sample().instance
            folder = root / ("V03-" + nonce)
            folder.mkdir()
            path = folder / "missing.m3d"
            path.touch()
            doc = SimpleNamespace(PathName=str(path), Changed=False, UserDataStoragesMng=Mock())
            log = dict(nonce=nonce, case="missing")
            (folder / "run.json").write_text(json.dumps(log), encoding="utf-8")
            read.return_value = None
            marker = doc.UserDataStoragesMng.Item.return_value.Item.return_value
            marker.GetObject.return_value = ("nonce", sample().instance, 0)
            with patch.object(storage, "_context", return_value=(object(), None)):
                with self.assertRaises(storage.StorageError):
                    fixture.inspect_saved(doc, root)
                marker.GetObject.return_value = ("nonce", nonce, 0)
                self.assertEqual(fixture.inspect_saved(doc, root), "MISSING")
            doc.UserDataStoragesMng.Add.assert_not_called()

    def test_explicit_probe_only(self):
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp) / "runs"):
            args = ["create", "100", "20", "0", sample().instance, "0"]
            self.assertEqual(worker.request_from_args(args)[1:], ("V02", "A"))
            self.assertEqual(worker.request_from_args(args + ["--probe", "V03"])[1:], ("V03", "A"))
            ini = Path(tmp) / "bin" / "Razvertka.ini"
            ini.parent.mkdir()
            ini.write_text("[worker]\nProbe=V03\nCase=C\n", encoding="utf-16")
            self.assertEqual(worker.request_from_args(args)[1:], ("V03", "C"))

    def test_reject_unrelated_file_and_wrong_instance(self):
        with TemporaryDirectory() as tmp, patch.object(storage, "read_record") as read:
            root = Path(tmp)
            record = sample()
            doc = SimpleNamespace(PathName=str(root / "A.m3d"), Changed=False)
            with self.assertRaises(storage.StorageError):
                fixture.inspect_saved(doc, root)
            read.assert_not_called()
            folder = root / ("V03-" + record.instance)
            folder.mkdir()
            path = folder / "A.m3d"
            path.touch()
            doc.PathName = str(path)
            read.return_value = sample()
            log = dict(nonce=record.instance, case="A", digest=fixture._digest(read.return_value))
            (folder / "run.json").write_text(json.dumps(log), encoding="utf-8")
            with self.assertRaises(storage.StorageError):
                fixture.inspect_saved(doc, root)
