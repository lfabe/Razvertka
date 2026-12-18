import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from uuid import uuid4

from probes.v24 import worker
from razvertka import workflow
from razvertka.catalog import Catalog, Prepared
from razvertka.kompas_v24 import storage, update
from razvertka.kompas_v24.tree import TreeSnapshot
from razvertka.record import decode, encode
from tests.test_record import sample


class Stub:
    key, title, group, algorithm = "test.stub", "Образец", "Проверка", 7

    def prepare(self, inputs):
        if set(inputs) != {"length"} or type(inputs["length"]) is not int or inputs["length"] <= 0:
            raise ValueError("length")
        return Prepared(dict(inputs), {}, {}, inputs["length"])

    def unpack(self, record):
        if set(record.features) != {"bar"} or record.seam or record.sheet:
            raise ValueError("schema")
        return self.prepare(record.input)

    def inspect_tree(self, doc, record):
        return TreeSnapshot({"bar": doc.bar}, {"bar": 42}, {}, {}, doc.flat, {}, (), ())

    def build(self, context, params, roles):
        if not roles:
            doc = context.create_part()
            doc.bar = NS(Reference=89)
        else:
            doc = context.session.document
            assert doc.bar is roles["bar"]
            context.mark()
        doc.length = params.geometry
        doc.flat = context.flat
        return {"bar": doc.bar}

    def verify(self, context, roles, params):
        if context.session.document.length != params.geometry:
            raise RuntimeError("wrong length")

    def measure(self, context, tree, record):
        doc = context.session.document
        return NS(length=doc.length, unfolded=doc.flat, complete=True,
                  changes={} if doc.length == record.input["length"] else {"length": doc.length})

    def same(self, left, right):
        return left.length == right.length

    def matches(self, actual, prepared):
        return actual.length == prepared.geometry


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog()
        self.catalog.register(Stub())
        self.doc = NS(PathName="", Reference=61, Application=NS(EnableTaskAccess=True),
                      EnableUndo=True, UndoContainer=False)
        self.session = NS(document=None, request=NS(nonce=uuid4()), assert_current=Mock())

        def create():
            self.session.document = self.doc
            return self.doc

        self.session.create_part = Mock(side_effect=create)
        self.raw = None

        def write(doc, record, *, catalog=None):
            self.assertIs(doc, self.doc)
            self.raw = encode(record, catalog=catalog)

        def read(doc, *, catalog=None):
            return decode(self.raw, catalog=catalog) if self.raw else None

        self.write = Mock(side_effect=write)
        self.read = Mock(side_effect=read)
        for obj, name, value in [
                (storage, "read_record", self.read), (storage, "write_record", self.write),
                (storage, "feature_ids", lambda doc, roles: {k: str(o.Reference) for k, o in roles.items()}),
                (update, "WindowsCom", lambda: NS(query=lambda obj, kind: obj))]:
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def create(self, inputs):
        return workflow.create(self.session, "test.stub", inputs, False, catalog=self.catalog)

    def test_unknown_key(self):
        with self.assertRaises(KeyError):
            workflow.create(self.session, "unknown", {}, False, catalog=self.catalog)
        self.read.assert_not_called()
        self.write.assert_not_called()
        self.session.create_part.assert_not_called()

    def test_second_element_without_dispatch_changes(self):
        with patch("geometry.Parameters.for_cone", side_effect=AssertionError("cone calculation")):
            start = self.create({"length": 125})
            reopened = workflow.inspect(self.session, catalog=self.catalog)
            self.assertEqual(start.record, reopened.record)
            result = workflow.edit(self.session, reopened, {"length": 250}, True, catalog=self.catalog)
        self.assertEqual((result.record.element, result.record.algorithm), ("test.stub", 7))
        self.assertEqual(result.record.features, {"bar": "89"})
        self.assertEqual(result.record.revision, 2)
        self.assertEqual(result.measurement.length, 250)
        self.assertTrue(result.measurement.unfolded)
        self.assertEqual(result.record.instance, start.record.instance)
        self.session.create_part.assert_called_once()
        self.assertEqual(self.write.call_count, 2)

    def test_cancel_and_invalid_input(self):
        self.assertIsNone(self.create(None))
        for bad in ({}, {"length": -1}):
            with self.assertRaises(ValueError):
                self.create(bad)
        self.write.assert_not_called()
        self.session.create_part.assert_not_called()
        before = self.create({"length": 20})
        self.write.reset_mock()
        self.assertIsNone(workflow.edit(self.session, before, None, False, catalog=self.catalog))
        with self.assertRaises(update.UpdateError):
            workflow.edit(self.session, before, {"length": 0}, False, catalog=self.catalog)
        self.write.assert_not_called()
        self.assertEqual(self.doc.length, 20)

    def test_stale_stub(self):
        before = self.create({"length": 20})
        self.doc.length = 21
        with self.assertRaises(update.UpdateError) as exc:
            workflow.edit(self.session, before, {"length": 40}, False, catalog=self.catalog)
        self.assertEqual(exc.exception.code, "STALE_SNAPSHOT")
        self.assertEqual(self.doc.length, 21)
        self.assertEqual(self.write.call_count, 1)

    def test_element_cannot_receive_live_objects_as_inputs(self):
        element = self.catalog.get("test.stub")
        with patch.object(element, "prepare", wraps=element.prepare) as prepare:
            with self.assertRaises(ValueError):
                self.create({"length": self.doc})
            prepare.assert_not_called()
        before = self.create({"length": 5})
        with patch.object(element, "prepare", wraps=element.prepare) as prepare:
            with self.assertRaises(update.UpdateError):
                workflow.edit(self.session, before, {"length": self.doc}, False, catalog=self.catalog)
            prepare.assert_not_called()
        self.assertEqual(self.write.call_count, 1)

    def test_one_new_part_even_on_failure(self):
        element = self.catalog.get("test.stub")
        with patch.object(element, "verify", side_effect=lambda ctx, *args: ctx.create_part()):
            with self.assertRaises(update.UpdateError) as err:
                self.create({"length": 20})
        self.assertEqual(err.exception.code, "CREATE_FAILED")
        self.write.assert_not_called()
        self.session.create_part.assert_called_once()
        self.assertTrue(self.doc.Application.EnableTaskAccess)

    def test_trial_requires_explicit_inputs_and_instance(self):
        args = ["edit", "100", "20", "10", str(uuid4()), "5"]
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp) / "runs"):
            self.assertEqual(worker.request_from_args(args)[1:], ("V02", "A"))
            instance = sample().instance
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                worker.request_from_args(args + ["--probe", "V08"])
            request, probe, trial = worker.request_from_args(
                args + ["--probe", "V08", "--case", "B", "--trial", instance])
            self.assertEqual((probe, trial.case, trial.instance), ("V08", "B", instance))

    def test_default_diagnostic_never_repairs_links(self):
        self.session.document = self.doc
        self.doc.Name = "trial"
        self.read.side_effect = lambda doc: sample()
        ask = Mock(return_value=True)
        with patch.object(worker, "connect", return_value=nullcontext(self.session)), \
                patch.object(worker.time, "monotonic", side_effect=[0, 5]), \
                patch.object(worker.tree, "inspect_tree", side_effect=worker.tree.MissingRole("cut")), \
                patch.object(worker.tree, "repair_link", return_value=None) as repair:
            worker.diagnose(NS(mode="edit"), Mock(), Mock(), ask=ask)
        repair.assert_not_called()
        ask.assert_not_called()

    def test_trial_offers_repair_before_rebuild(self):
        record = sample()
        self.session.document = self.doc
        self.read.side_effect = lambda doc: record
        missing = worker.tree.MissingRole("cut")
        ask = Mock(return_value=False)
        report = Mock()
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp)), \
                patch.object(workflow, "inspect", side_effect=missing), \
                patch.object(worker.tree, "inspect_tree", side_effect=missing), \
                patch.object(worker.tree, "repair_link") as repair, patch.object(workflow, "edit") as edit:
            path = Path(tmp) / ("V08-" + record.instance) / "trial.m3d"
            path.parent.mkdir()
            path.touch()
            self.doc.PathName = str(path)
            worker.probe_workflow(self.session, "edit", worker.Trial("B", record.instance),
                                  report, Mock(), ask)
            self.assertIn("вырез нахлёста", ask.call_args.args[0])
            report.assert_called_with("CANCELLED")
            repair.assert_not_called()
            edit.assert_not_called()
            self.assertFalse(path.with_suffix(".in-progress").exists())

    def test_failed_selection_does_not_lock_trial(self):
        record = sample()
        self.session.document = self.doc
        self.read.side_effect = lambda doc: record
        missing = worker.tree.MissingRole("cut")
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp)), \
                patch.object(workflow, "inspect", side_effect=missing), \
                patch.object(worker.tree, "inspect_tree", side_effect=missing), \
                patch.object(worker.tree, "repair_link", side_effect=[RuntimeError("selection"), None]) as repair:
            path = Path(tmp) / ("V08-" + record.instance) / "trial.m3d"
            path.parent.mkdir()
            path.touch()
            self.doc.PathName = str(path)
            args = (self.session, "edit", worker.Trial("B", record.instance), Mock(), Mock(), lambda _: True)
            with self.assertRaisesRegex(RuntimeError, "selection"):
                worker.probe_workflow(*args)
            self.assertFalse(path.with_suffix(".in-progress").exists())
            worker.probe_workflow(*args)
            self.assertEqual(repair.call_count, 2)
            self.write.assert_not_called()

    def test_trial_rejects_copy_and_wrong_instance(self):
        record = sample()
        before = NS(record=record, measurement=NS(unfolded=True))
        self.session.document = self.doc
        self.read.side_effect = lambda doc: record
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp)), \
                patch.object(workflow, "inspect", return_value=before), patch.object(workflow, "edit") as edit:
            folder = Path(tmp) / ("V08-" + record.instance)
            folder.mkdir()
            for name, instance in (("copy.m3d", record.instance), ("trial.m3d", str(uuid4()))):
                self.doc.PathName = str(folder / name)
                Path(self.doc.PathName).touch()
                with self.assertRaises(update.UpdateError) as error:
                    worker.probe_workflow(self.session, "edit", worker.Trial("B", instance), Mock(), Mock())
                self.assertEqual(error.exception.code, "NOT_TRIAL")
                edit.assert_not_called()
            edit.side_effect = update.UpdateError("RECOVERY_UNVERIFIED", "failure")
            for _ in range(2):
                with self.assertRaises(update.UpdateError) as error:
                    worker.probe_workflow(self.session, "edit", worker.Trial("B", record.instance), Mock(), Mock())
                self.assertEqual(error.exception.code, "RECOVERY_UNVERIFIED")
            edit.assert_called_once()
            self.assertEqual(edit.call_args.args[2]["D"], 500)
            self.assertTrue(edit.call_args.args[3])
