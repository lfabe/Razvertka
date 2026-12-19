"""Task 7. Exercise the transaction with a document that already has unsaved edits."""
from contextlib import nullcontext
from dataclasses import replace
import math
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from geometry import Parameters, flat_lap_curves, shell_profile
from razvertka.elements.cone_02 import edit as cone_edit
from razvertka.elements.cone_02.adapter import EditRequest
from razvertka.elements.cone_02.reader import Measurement
from probes.v24 import worker
from razvertka.kompas_v24 import update
from razvertka.kompas_v24.session import SessionError
from razvertka.kompas_v24.tree import TreeSnapshot, Feature, TYPES
from tests.test_record import sample


B = EditRequest("outer", 500, 120, 600, 1.5, 12, False)


class SketchTests(unittest.TestCase):
    def test_invalid_root_with_foreign_hole_still_requires_solid_body(self):
        body = NS(IsSolid=True)
        root = NS(Valid=False, ObjectError=0, ResultBodies=(body,))
        com = NS(query=lambda obj, kind: obj)
        hole = Feature(25, 77, "Отверстие", False, False, 54, None)
        snapshot = NS(foreign=(hole,), issues=(hole,))
        self.assertIs(cone_edit._body(com, root, snapshot), root)
        with self.assertRaises(RuntimeError):
            cone_edit._body(com, root, NS(foreign=(), issues=()))
        body.IsSolid = False
        with self.assertRaises(RuntimeError):
            cone_edit._body(com, root, snapshot)

    def test_profile_updates_existing_arcs_in_geometric_order(self):
        arcs = [NS(X1=a["start"][0], Y1=a["start"][1], X2=a["end"][0], Y2=a["end"][1],
                   Xc=a["center"][0], Yc=a["center"][1], Radius=a["radius"], Direction=False,
                   Angle1=a["start_deg"], Angle2=a["end_deg"], Update=Mock(return_value=True))
                for a in shell_profile(Parameters())]
        shuffled = [arcs[i] for i in (2, 0, 3, 1)]
        geo = NS(Arcs=NS(Count=4, Item=shuffled.__getitem__))
        params = B.next_record(sample()).parameters()
        with patch.object(cone_edit, "_sketch", return_value=nullcontext((None, geo))):
            cone_edit._profile(NS(query=lambda obj, kind: obj), object(), params, Mock())
        for arc, target in zip(arcs, shell_profile(params)):
            arc.Update.assert_called_once_with()
            self.assertEqual((arc.Xc, arc.Yc), target["center"])
            self.assertEqual(arc.Radius, target["radius"])
            self.assertEqual(arc.Angle2, target["end_deg"])

    def test_partial_sketch_failure_marks_first_write(self):
        arcs = [NS(X1=a["start"][0], Y1=a["start"][1], X2=a["end"][0], Y2=a["end"][1],
                   Xc=a["center"][0], Yc=a["center"][1], Radius=a["radius"], Direction=False,
                   Angle1=a["start_deg"], Angle2=a["end_deg"], Update=Mock(return_value=True))
                for a in shell_profile(Parameters())]
        arcs[1].Update.side_effect = RuntimeError("second arc")
        geo = NS(Arcs=NS(Count=4, Item=arcs.__getitem__))
        mark = Mock()
        com = NS(query=lambda obj, kind: obj)
        with patch.object(cone_edit, "_sketch", return_value=nullcontext((None, geo))), \
                self.assertRaisesRegex(RuntimeError, "second arc"):
            cone_edit._profile(com, object(), B.next_record(sample()).parameters(), mark)
        mark.assert_called_once()
        spline = NS(SetNurbsParams=Mock(return_value=True), Update=Mock(side_effect=[True, False]))
        geo = NS(Nurbses=NS(Count=3, Item=lambda i: spline), LineSegments=NS(Count=3))
        com.client = Mock()
        com.pc = NS(VT_ARRAY=1, VT_R8=2)
        mark.reset_mock()
        with patch.object(cone_edit, "_sketch", return_value=nullcontext((None, geo))), \
                self.assertRaisesRegex(RuntimeError, "подрезки"):
            cone_edit._trim(com, object(), [([1j], [1.])] * 3, [], mark)
        mark.assert_called_once()

    def test_contour_uses_actual_radius_axes_and_mirror(self):
        p = B.next_record(sample()).parameters()
        radius = 211.87
        center, axis = 15+6j, 1j
        def point(z):
            return True, z.real, z.imag, 0.
        small = NS(IsArc=True, MathCurve=NS(Radius=radius, GetCentre=lambda: point(center)))
        large = NS(IsArc=True, MathCurve=NS(Radius=radius+p.height*p.s))
        start = center + axis*large.MathCurve.Radius
        sketch = NS(GetPointProjectionToXY=lambda x, y, z: (True, x, y))
        transition = NS(GetDistanceToPoint=lambda x, y, z: abs(complex(x, y)-start))
        for sign in (-1, 1):
            angle = sign * math.radians(p.lead_degrees) * p.k / p.s
            end = center + (start-center) * complex(math.cos(angle), math.sin(angle))
            large.GetPoint = lambda flag: point(end if flag else start)
            with patch.object(cone_edit, "edges", return_value=[large, small]):
                curves, border = cone_edit._contour(None, sketch, object(), transition, p)
            self.assertEqual(border[0], curves[-1][0][-1])
            self.assertEqual(border[-1], curves[0][0][0])
            for (poles, weights), (expected, w) in zip(curves, flat_lap_curves(p, radius)):
                self.assertEqual(weights, w)
                for actual, target in zip(poles, expected):
                    local = (actual-center)/axis
                    self.assertAlmostEqual(local.real, target.real)
                    self.assertAlmostEqual(local.imag, sign*target.imag)

    def test_end_edit_on_error(self):
        sketch = NS(BeginEdit=Mock(return_value=None), EndEdit=Mock(return_value=True))
        sketch.BeginEdit.return_value = NS(ViewsAndLayersManager=NS(Views=NS(ActiveView=object())))
        with self.assertRaisesRegex(RuntimeError, "edit failed"):
            with cone_edit._sketch(NS(query=lambda obj, kind: obj), sketch):
                raise RuntimeError("edit failed")
        sketch.EndEdit.assert_called_once_with()


class Model:
    Reference = 42
    ReadOnly = False
    EnableUndo = True
    UndoContainer = False
    EnableTaskAccess = True
    Changed = True

    def __init__(self):
        self.record = replace(sample(), input=dict(basis="outer", D=300, d=80, H=400, s=2))
        self.live = Measurement(320, 100, 400, 2, 6, "outer", False,
                                {"D": (300, 320), "d": (80, 100)}, {})
        self.roles = {k: NS(Reference=i) for i, k in enumerate(TYPES, 1)}
        self.roles["profile"].BeginEdit = Mock()
        self.roles["profile"].EndEdit = Mock(return_value=True)
        self.foreign = []
        self.writes = []
        self.Application = self
        self.Documents = Mock()
        self.Save, self.SaveAs, self.ClearUndo = Mock(), Mock(), Mock()
        self.session = NS(document=self, assert_current=Mock())
        self.undo_fails = False
        self.fault = None

    def inspect(self, *args):
        return TreeSnapshot(self.roles, TYPES, {}, {}, self.live.unfolded, {},
                            tuple(self.foreign), ())

    def change(self, session, snapshot, p, flat, mark):
        self.old = self.record, self.live, list(self.foreign)
        self.writes.append("profile")
        self.live = replace(self.live, D=p.bottom)
        mark()
        if self.fault == "profile":
            raise RuntimeError("profile")
        self.writes.append("cut")
        self.live = Measurement(p.bottom, p.top, p.height, p.thickness, p.lap,
                                "outer", flat, {}, {})
        if self.fault == "cut":
            raise RuntimeError("cut")
        if self.foreign:
            self.foreign[0] = replace(self.foreign[0], error=32)
        return self.inspect()

    def write(self, doc, record, *, catalog=None):
        self.writes.append("storage")
        self.record = record
        if self.fault == "write":
            raise RuntimeError("write")

    def read(self, doc, *, catalog=None):
        if self.fault == "control" and self.record.revision > 1:
            self.fault = None
            raise RuntimeError("control")
        return self.record

    def IsKompasCommandEnable(self, cmd):
        return True

    def ExecuteKompasCommand(self, cmd, post):
        self.writes.append("undo")
        if self.undo_fails:
            return False
        self.record, self.live, self.foreign = self.old
        return True


class UpdateTests(unittest.TestCase):
    def model(self):
        api = Model()
        for obj, name, value in [
            (update.storage, "read_record", api.read),
            (update.storage, "write_record", api.write),
            (update.tree, "inspect_tree", api.inspect),
            (cone_edit, "measure_cone", lambda *args: api.live),
            (cone_edit, "change", api.change),
            (update, "WindowsCom", lambda: NS(query=lambda obj, kind: obj)),
        ]:
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        return api

    def test_stale_snapshot(self):
        for field in ("document", "revision", "radius", "feature", "flat", "role"):
            with self.subTest(field=field):
                api = self.model()
                session = api.session
                before = update.capture(session)
                if field == "document":
                    session.document = Model()
                elif field == "revision":
                    api.record = replace(api.record, revision=2)
                elif field == "radius":
                    api.live = replace(api.live, D=321)
                elif field == "flat":
                    api.live = replace(api.live, unfolded=True)
                elif field == "role":
                    api.roles["cut"].Reference += 100
                else:
                    api.foreign.append(Feature(25, 77, "Отверстие", False, True, 0, None))
                with self.assertRaises(update.UpdateError) as ctx:
                    update.apply_edit(session, before, B)
                self.assertEqual(ctx.exception.code, "STALE_SNAPSHOT")
                self.assertEqual(api.writes, [])
                self.assertTrue(api.EnableTaskAccess)

    def test_real_session_tab_switch_is_stale(self):
        api = self.model()
        before = update.capture(api.session)
        api.session.assert_current.side_effect = SessionError("DOCUMENT_CHANGED")
        with self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, before, B)
        self.assertEqual(ctx.exception.code, "STALE_SNAPSHOT")
        self.assertEqual(api.writes, [])

    def test_block_when_measurement_partial(self):
        api = self.model()
        api.live = replace(api.live, L=None, errors={"L": "Разрыв кромки"})
        before = update.capture(api.session)
        with self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, before, B)
        self.assertEqual(ctx.exception.code, "INCOMPLETE")
        self.assertEqual(api.writes, [])

    def test_two_changes_in_place_from_flat(self):
        api = self.model()
        api.live = replace(api.live, D=300, d=80, changes={}, unfolded=True)
        a = update.capture(api.session)
        snapshots = []
        def snapshot():
            self.assertTrue(api.UndoContainer)
            snapshots.append(api.record.revision)
            return True
        api.roles["profile"].EndEdit.side_effect = snapshot
        b = update.apply_edit(api.session, a, B)
        returned = update.apply_edit(api.session, b, EditRequest("outer", 300, 80, 400, 2, 6, True))
        self.assertEqual([s.record.revision for s in (a, b, returned)], [1, 2, 3])
        self.assertEqual([s.measurement.L for s in (a, b, returned)], [6, 12, 6])
        self.assertEqual(returned.measurement, a.measurement)
        self.assertIs(returned.document, a.document)
        self.assertEqual(returned.roles, a.roles)
        self.assertEqual(snapshots, [2, 3])

    def test_native_undo_disabled_is_preserved(self):
        api = self.model()
        api.EnableUndo = False
        with self.assertRaises(update.UpdateError):
            update.apply_edit(api.session, update.capture(api.session), B)
        self.assertFalse(api.EnableUndo)
        self.assertEqual(api.writes, [])

    def test_failed_update_restores_manual_edit(self):
        for flat, fault in product((False, True), ("profile", "cut", "write", "control")):
            with self.subTest(flat=flat, fault=fault):
                api = self.model()
                api.live = replace(api.live, unfolded=flat)
                api.fault = fault
                session = api.session
                before = update.capture(session)
                with self.assertRaises(update.UpdateError) as ctx:
                    update.apply_edit(session, before, B)
                self.assertEqual(ctx.exception.code, "RECOVERED")
                self.assertEqual(update.capture(session), before)
                self.assertEqual(api.live.D, 320)
                self.assertEqual(api.record.input["D"], 300)
                self.assertEqual(api.writes.count("undo"), 1)
                self.assertTrue(api.EnableTaskAccess)
                self.assertFalse(api.UndoContainer)
                for op in (api.Save, api.SaveAs, api.Documents.Add, api.ClearUndo):
                    op.assert_not_called()

    def test_rollback_failure_blocks_retry(self):
        api = self.model()
        api.fault = "cut"
        api.undo_fails = True
        before = update.capture(api.session)
        for _ in range(2):
            with self.assertRaises(update.UpdateError) as ctx:
                update.apply_edit(api.session, before, B)
            self.assertEqual(ctx.exception.code, "RECOVERY_UNVERIFIED")
        self.assertEqual(api.writes.count("profile"), 1)
        self.assertTrue(api.EnableTaskAccess)

    def test_native_undo_returns_false_after_restoring_document(self):
        api = self.model()
        before = update.capture(api.session)
        api.fault = "write"
        execute = api.ExecuteKompasCommand
        api.ExecuteKompasCommand = lambda cmd, post: not execute(cmd, post)
        with self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, before, B)
        self.assertEqual(ctx.exception.code, "RECOVERED")
        self.assertEqual(update.capture(api.session), before)

    def test_lost_group_does_not_undo_previous_step(self):
        api = self.model()
        before = update.capture(api.session)

        def lost(session, snapshot, p, flat, mark):
            mark()
            api.UndoContainer = False
            raise RuntimeError("group lost")

        with patch.object(cone_edit, "change", lost), self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, before, B)
        self.assertEqual(ctx.exception.code, "RECOVERY_UNVERIFIED")
        self.assertNotIn("undo", api.writes)

    def test_link_repair_failure_between_note_and_value(self):
        api = self.model()
        old = api.record
        profile = Mock()

        def finish():
            api.old = old, api.live, api.foreign
            return True
        profile.EndEdit.side_effect = finish

        def fail(doc, record):
            self.assertTrue(doc.UndoContainer)
            self.assertFalse(doc.EnableTaskAccess)
            profile.EndEdit.assert_called_once()
            doc.record = record
            raise RuntimeError("Value")
        with patch.object(update.storage, "resolve_roles", return_value={"profile": profile}), \
                patch.object(update.storage, "write_record", fail), self.assertRaises(update.UpdateError) as ctx:
            update.repair_record(api.session, old, replace(old, revision=2))
        profile.BeginEdit.assert_called_once()
        profile.EndEdit.assert_called_once()
        self.assertEqual(ctx.exception.code, "RECOVERED")
        self.assertEqual(api.record, old)
        self.assertEqual(api.writes, ["undo"])
        self.assertTrue(api.EnableTaskAccess)
        self.assertFalse(api.UndoContainer)

    def test_untouched_group_does_not_undo_previous_step(self):
        api = self.model()
        before = update.capture(api.session)
        with patch.object(cone_edit, "change", side_effect=RuntimeError("profile unavailable")), \
                self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, before, B)
        self.assertEqual(ctx.exception.code, "RECOVERED")
        self.assertEqual(api.writes, [])

    def test_noop_cannot_consume_previous_undo(self):
        api = self.model()
        api.live = replace(api.live, D=300, d=80, changes={})
        before = update.capture(api.session)
        unchanged = EditRequest("outer", 300, 80, 400, 2, 6, False)
        self.assertEqual(update.apply_edit(api.session, before, unchanged), before)
        self.assertEqual(api.writes, [])

    def test_foreign_removal_rolls_back(self):
        api = self.model()
        api.foreign = [Feature(25, 77, "Отверстие", False, True, 0, None)]
        before = update.capture(api.session)
        def remove(*args):
            api.change(*args)
            api.foreign.clear()
        with patch.object(cone_edit, "change", remove), self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, before, B)
        self.assertEqual(ctx.exception.code, "RECOVERED")
        self.assertEqual(update.capture(api.session), before)

    def test_undo_must_restore_revision_without_rewriting_base(self):
        api = self.model()
        old = api.record
        api.fault = "write"
        undo = api.ExecuteKompasCommand
        def geometry_only(*args):
            undo(*args)
            api.record = B.next_record(old)
            return True
        api.ExecuteKompasCommand = geometry_only
        with patch.object(update.storage, "_context") as context, self.assertRaises(update.UpdateError) as ctx:
            update.apply_edit(api.session, update.capture(api.session), B)
        self.assertEqual(ctx.exception.code, "RECOVERY_UNVERIFIED")
        context.assert_not_called()

    def test_preserve_foreign_error_and_suppression(self):
        api = self.model()
        api.foreign = [Feature(25, 77, "Отверстие", False, True, 0, None),
                       Feature(26, 26, "Вырез", True, False, 5, None)]
        before = update.capture(api.session)
        with patch.object(update.tree, "highlight_issues") as highlight:
            result = update.apply_edit(api.session, before, B)
            highlight.assert_called_once_with(api, result.tree)
        self.assertEqual(result.record.instance, before.record.instance)
        self.assertEqual(result.record.revision, 2)
        self.assertEqual(result.measurement.L, 12)
        self.assertEqual([node.error for node in result.tree.issues], [32])
        self.assertTrue(result.tree.foreign[1].excluded)
        self.assertNotIn("undo", api.writes)

    def test_explicit_worker_only_on_dedicated_copy(self):
        api = self.model()
        args = ["edit", "100", "20", "10", api.record.instance, "5", "--probe", "V06", "--case", "B"]
        self.assertEqual(worker.request_from_args(args)[1:], ("V06", "B"))
        report, display = Mock(), Mock()
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp)), \
                patch.object(worker, "UPDATES_VERIFIED", True):
            folder = Path(tmp) / ("V06-" + api.record.instance)
            folder.mkdir()
            path = folder / "trial.m3d"
            path.touch()
            api.PathName = str(Path(tmp) / "other.m3d")
            with self.assertRaises(update.UpdateError):
                worker.probe_update(api.session, "B", report, display)
            self.assertEqual(api.writes, [])
            api.PathName = str(path)
            with patch.object(worker, "apply_edit", side_effect=worker.tree.GuardError("STALE", "tree")), \
                    self.assertRaises(worker.tree.GuardError):
                worker.probe_update(api.session, "B", report, display)
            self.assertEqual(list(folder.iterdir()), [path])
            worker.probe_update(api.session, "B", report, display)
            self.assertEqual(api.record.revision, 2)
            self.assertEqual(report.call_args.args[0], "UPDATED")
            self.assertEqual(list(folder.iterdir()), [path])

    def test_trial_save_as_before_lock_blocks_edit_and_repair(self):
        api = self.model()
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp)):
            folder = Path(tmp) / ("V08-" + api.record.instance)
            folder.mkdir()
            path = folder / "trial.m3d"
            path.touch()
            api.PathName = str(path)
            original = worker.workflow.edit

            def switch(*args, **kwargs):
                api.PathName = str(Path(tmp) / "other.m3d")
                return original(*args, **kwargs)

            with patch.object(worker.workflow, "edit", switch), self.assertRaises(update.UpdateError) as error:
                worker.probe_workflow(api.session, "edit", worker.Trial("B", api.record.instance), Mock(), Mock())
            self.assertEqual(error.exception.code, "STALE_SNAPSHOT")
            self.assertEqual(api.writes, [])
            self.assertFalse(path.with_suffix(".in-progress").exists())
            api.session.expected_path = path
            with patch.object(update.tree, "anchor_repair") as anchor, self.assertRaises(update.UpdateError):
                update.repair_record(api.session, api.record, replace(api.record, revision=2))
            anchor.assert_not_called()
            self.assertTrue(api.EnableTaskAccess)

    def test_failed_recovery_blocks_new_worker_on_same_file(self):
        api = self.model()
        api.undo_fails, api.fault = True, "cut"
        with TemporaryDirectory() as tmp, patch.object(worker, "RUNS", Path(tmp)), \
                patch.object(worker, "UPDATES_VERIFIED", True):
            folder = Path(tmp) / ("V06-" + api.record.instance)
            folder.mkdir()
            path = folder / "trial.m3d"
            path.touch()
            api.PathName = str(path)
            for _ in range(2):
                api.session = NS(document=api, assert_current=Mock())
                with self.assertRaises(update.UpdateError) as ctx:
                    worker.probe_update(api.session, "B", Mock(), Mock())
                self.assertEqual(ctx.exception.code, "RECOVERY_UNVERIFIED")
            self.assertEqual(api.writes.count("profile"), 1)

    def test_no_writes_for_invalid_request_or_busy_undo(self):
        api = self.model()
        before = update.capture(api.session)
        for request in (replace(B, L=-1), replace(B, basis="invalid"), B):
            api.UndoContainer = request == B
            with self.assertRaises(update.UpdateError):
                update.apply_edit(api.session, before, request)
            self.assertEqual(api.UndoContainer, request == B)
            self.assertEqual(api.writes, [])
