"""V05: values come from the live shell and its contact edge, never from saved input."""
import math
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from razvertka.elements.cone_02 import reader
from probes.v24 import worker
from tests.test_record import sample


class ConeReaderTests(unittest.TestCase):
    def setUp(self):
        self.record = sample()
        self.record.input.update(basis="outer", D=300, d=80, H=400, s=2)
        self.tree = NS(unfolded=False)
        self.doc = NS(writes=[])
        self.actual = reader.Shell(160, 400, 2, math.degrees(math.atan(.275)))
        self.width = lambda t: 8.
        self.contact = 0.
        self.seen = []

    def body_parameters(self, tree, values):
        values.update(H=self.actual.height, s=self.actual.thickness)
        return self.actual.height, self.actual.thickness, self.actual.draft

    def measure(self):
        @contextmanager
        def folded(doc, tree, record):
            self.seen.append((doc, tree.unfolded))
            yield self.faces

        with patch.object(reader, "_body_parameters", self.body_parameters), \
                patch.object(reader, "_read_shell", return_value=self.actual), \
                patch.object(reader, "_folded", folded):
            return reader.measure_cone(self.doc, self.tree, self.record)

    def faces(self, shell):
        def point(t):
            z = shell.height*t
            r = shell.radius_at(z)
            angle = self.width(t)/r
            return True, r*math.cos(angle), r*math.sin(angle), z

        curve = NS(ParamMin=0., ParamMax=1., GetPoint=point)
        wall = NS(GetDistanceToPoint=lambda *xyz: 0.)
        lip = NS(GetDistanceToPoint=lambda *xyz: self.contact)
        return wall, [(lip, [curve])]

    def test_manual_diameter(self):
        m = self.measure()
        self.assertEqual(m.D, 320)
        self.assertAlmostEqual(m.d, 100, delta=.001)
        self.assertAlmostEqual(m.L, 8, delta=.001)
        self.assertEqual((m.H, m.s, m.basis), (400, 2, "outer"))
        self.assertEqual(set(m.changes), {"D", "d", "L"})
        self.assertTrue(m.complete)

    def test_inner_basis(self):
        self.record.input.update(basis="inner", D=200, d=80, H=80, s=2.4)
        self.actual = reader.Shell(103, 80, 2.4, math.degrees(math.atan(.75)))
        self.width = lambda t: 6.
        m = self.measure()
        self.assertAlmostEqual(m.D, 200)
        self.assertAlmostEqual(m.d, 80)
        self.assertFalse(m.changes)

    def test_nonconstant_lap(self):
        self.width = lambda t: 6.02 if abs(t-.5) < .0001 else 6.
        m = self.measure()
        self.assertIsNone(m.L)
        self.assertIn("L", m.errors)
        self.assertFalse(m.complete)
        self.assertEqual(m.D, 320)

    def measure_flat(self, stale=False, changed_on_fold=False):
        self.tree.unfolded = True
        source, copy = NS(Unfold=True), NS(Unfold=True)
        part = NS(SheetMetalBendUnfoldParameters=source)
        clone = NS(SheetMetalBendUnfoldParameters=copy)
        hidden = NS(Reference=2, TopPart=clone, Visible=False, Close=Mock())
        doc = NS(Reference=1, Changed=True, PathName="old.m3d", TopPart=part)

        def save(path):
            Path(path).write_bytes(b"current")
            return True

        def open_copy(path, visible, readonly):
            self.assertEqual(Path(path).read_bytes(), b"current")
            self.assertFalse(visible)
            hidden.PathName = path
            return hidden

        part.SaveAs = save
        doc.Application = NS(ActiveDocument=doc, Documents=NS(Open=open_copy))
        flat, folded = NS(unfolded=True), NS(unfolded=False)
        def shell(tree, *params):
            if changed_on_fold and tree is folded:
                return reader.Shell(150, 400, 2, self.actual.draft)
            return self.actual

        def fingerprint(tree):
            return shell(tree), ["old" if stale and tree is flat else "current"]

        with TemporaryDirectory() as tmp, patch.object(reader, "RUNS", Path(tmp)), \
                patch.object(reader, "WindowsCom", return_value=NS(query=lambda obj, kind: obj)), \
                patch.object(reader.storage, "read_record", return_value=self.record), \
                patch.object(reader, "_body_parameters", self.body_parameters), \
                patch.object(reader, "_read_shell", side_effect=shell), \
                patch.object(reader, "_fingerprint", side_effect=fingerprint), \
                patch.object(reader, "inspect_tree", side_effect=[flat, folded]), \
                patch.object(reader, "_surface_reader", return_value=self.faces):
            result = reader.measure_cone(doc, self.tree, self.record)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        hidden.Close.assert_called_once_with(0)
        self.assertTrue(source.Unfold and doc.Changed and result.unfolded)
        self.assertEqual(copy.Unfold, stale)
        return result

    def test_flat_unsaved(self):
        result = self.measure_flat()
        self.assertTrue(result.complete, result.errors)
        self.assertEqual(result.D, 320)

    def test_stale_flat_copy(self):
        result = self.measure_flat(stale=True)
        self.assertFalse(result.complete)
        self.assertIsNone(result.L)
        self.assertEqual(result.H, 400)

    def test_geometry_changed_when_folding(self):
        result = self.measure_flat(changed_on_fold=True)
        self.assertFalse(result.complete)
        self.assertIsNone(result.L)

    def test_lost_contact(self):
        self.contact = .002
        self.assertIsNone(self.measure().L)

    def test_unreadable_profile_preserves_depth_and_thickness(self):
        self.tree.roles = {"shell": NS(
            Direction=0, ThicknessDirection=True, DraftOutward=lambda side: True,
            KeepRadius=False, Depth=lambda side: 390., Thickness=1.9,
            DraftValue=lambda side: 15.), "profile": object()}
        with patch.object(reader, "WindowsCom", return_value=NS(query=lambda obj, kind: obj)), \
                patch.object(reader, "model_objects", return_value=[]):
            result = reader.measure_cone(self.doc, self.tree, self.record)
        self.assertEqual((result.H, result.s), (390, 1.9))
        self.assertEqual(set(result.errors), {"D", "d", "L"})
        self.assertEqual(set(result.changes), {"H", "s"})

    def test_invalid_body_field_keeps_other_live_dimensions(self):
        for depth, thickness, draft, expected in [
                (390., 1.9, 0., {"H": 390., "s": 1.9}),
                (390., 1.9, RuntimeError("DraftValue"), {"H": 390., "s": 1.9}),
                (0., 1.9, 15., {"s": 1.9}),
                (390., None, 15., {"H": 390.})]:
            with self.subTest(depth=depth, thickness=thickness, draft=draft):
                body = NS(Direction=0, ThicknessDirection=True, DraftOutward=lambda side: True,
                          KeepRadius=False, Depth=lambda side: depth, Thickness=thickness,
                          DraftValue=Mock(side_effect=[draft]))
                self.tree.roles = {"shell": body}
                with patch.object(reader, "WindowsCom", return_value=NS(query=lambda obj, kind: obj)):
                    result = reader.measure_cone(self.doc, self.tree, self.record)
                self.assertEqual(set(result.changes), set(expected))
                self.assertEqual(set(result.errors), {"D", "d", "H", "s", "L"} - expected.keys())
                for field, value in expected.items():
                    self.assertEqual(getattr(result, field), value)
                self.assertFalse(result.complete)

    def test_worker_displays_changes_and_missing_width(self):
        args = ["edit", "100", "20", "10", self.record.instance, "5", "--probe", "V05"]
        self.assertEqual(worker.request_from_args(args)[1], "V05")
        self.contact = .002
        result = self.measure()
        session = Mock(document=self.doc, assert_current=Mock())
        report, display = Mock(), Mock()
        with patch.object(worker.tree, "inspect_tree", return_value=self.tree), \
                patch.object(reader, "measure_cone", return_value=result), \
                patch.object(worker.storage, "write_record") as write:
            worker.probe_dimensions(session, self.record, report, display)
        write.assert_not_called()
        self.assertEqual(report.call_args.args[0], "PARTIAL")
        self.assertIsNone(report.call_args.args[1]["L"])
        message, warning = display.call_args.args
        self.assertTrue(warning)
        self.assertIn("D = 320", message)
        self.assertIn("было 300", message)
        self.assertIn(result.errors["L"], message)
        self.assertNotIn("L = 6", message)
        self.assertGreaterEqual(session.assert_current.call_count, 2)

    def test_ambiguous_boundary(self):
        original = self.faces
        def duplicate(shell):
            wall, candidates = original(shell)
            return wall, candidates * 2
        self.faces = duplicate
        self.assertIsNone(self.measure().L)
