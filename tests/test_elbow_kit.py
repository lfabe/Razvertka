"""Verify variable length kits against files, independent identities and the restart journal."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture, validate_change
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.records import dump, load, match
from razvertka.composite.recovery import resume
from razvertka.elements.elbow_01.adapter import Elbow
from tests.elbow_cases import nominal
from tests.kit_fake import FakeBackend, PowerLoss


class ElbowKit(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.element = Elbow()

    def build(self, count=2, name='Отвод'):
        self.backend = b = FakeBackend()
        root = create(b, self.element, nominal(count), self.parent, name)
        self.files = dict(b.paths)
        self.folder = self.files['root'].parent
        self.content = self.data()
        b.saves.clear()
        b.calls.clear()
        snap = capture(b, self.element)
        self.assertEqual(root, snap.root)
        self.assertFalse(snap.changes or snap.movements or snap.conflicts)
        return snap

    def data(self):
        return {r: path.read_bytes() for r, path in self.files.items()}

    def test_record_composition_and_identity(self):
        for m in (1, 2, 4):
            snap = self.build(m, 'Отвод '+str(m))
            root = load(dump(snap.root))
            self.assertEqual(root, snap.root)
            self.assertEqual(len(set(self.files.values())), m+3)
            self.assertEqual(len({link.instance for link in root.links}), m+2)
            self.assertEqual(len({link.occurrence for link in root.links}), m+2)
            match(root, dict(snap.children))
            with self.assertRaises(KitError):
                dump(replace(root, inputs=nominal(m+1)))
            with self.assertRaises(KitError):
                dump(replace(root, links=root.links[:-1]))
            if m > 1:
                children = dict(snap.children)
                a, b = children['sector01'], children['sector02']
                children.update(sector01=replace(b, role=a.role), sector02=replace(a, role=b.role))
                with self.assertRaises(KitError):
                    match(root, children)

    def test_independent_seam_and_stable_references(self):
        original = self.build()
        b = self.backend
        b.active_role = 'sector02'
        before = capture(b, self.element)
        for key in ('B1', 'B2', 'B4', 'R', 'm'):
            with self.subTest(key=key), self.assertRaises(KitError):
                validate_change(before, {key:22.})
        with self.assertRaises(KitError):
            validate_change(before, dict(before.actual, B3=22., L1=101.))
        self.assertEqual(self.data(), self.content)
        result = edit(b, before, {'B3':123.})
        self.assertEqual((result.code, result.revision), ('UPDATED', 2))
        self.assertEqual(b.rebuilt, ['sector02'])
        self.assertEqual(b.active_role, 'sector02')
        after = capture(b, self.element)
        self.assertAlmostEqual(after.actual['B3'], 123.)
        self.assertEqual(after.placements, original.placements)
        for role, child in after.children.items():
            prev = before.children[role].record
            self.assertEqual(child.record.instance, prev.instance)
            self.assertEqual(child.record.features, prev.features)
            self.assertEqual(child.record.revision, 1+(role=='sector02'))
        for role, data in self.content.items():
            self.assertEqual((result.backup/self.files[role].name).read_bytes(), data)

    def test_count_change_denied_before_writes(self):
        before = self.build()
        for values in (nominal(1), nominal(3), dict(nominal(), m=4)):
            with self.assertRaises(KitError):
                edit(self.backend, before, values)
            self.assertEqual(self.data(), self.content)
            self.assertFalse(self.backend.saves)
            self.assertFalse(before.backup.exists())

    def test_all_dimensions_and_end_seams(self):
        before = self.build(3)
        b = self.backend
        values = nominal(3, R=275., A=112., L1=70., L2=170., D=196., basis='inner', B1=0.)
        result = edit(b, before, values)
        self.assertEqual(result.code, 'UPDATED')
        b.active_role = 'outlet'
        snap = capture(b, self.element)
        self.assertEqual(set(b.rebuilt), set(snap.children))
        for k,v in values.items():
            if k != 'basis':
                self.assertAlmostEqual(snap.actual[k], v)
        self.assertFalse(snap.movements or snap.changes)
        self.assertEqual(edit(b, snap, {'B5':355.}).code, 'UPDATED')
        self.assertEqual(capture(b, self.element).actual['B5'], 355.)

    def test_inferred_radius_inside_lap_can_be_corrected_from_root(self):
        b = FakeBackend()
        create(b, self.element, nominal(1, A=180., B1=180.), self.parent, 'Крутой отвод')
        b.change('sector01', H=402.)
        b.saves.clear()
        snap = capture(b, self.element)
        self.assertEqual(set(snap.conflicts), {'R'})
        self.assertAlmostEqual(snap.conflicts['R'].values['sector01'], 101.)
        page = self.element.form(snap)
        self.assertIsNone(page.inputs['R'])
        self.assertAlmostEqual(page.inputs['L1'], 299.)
        self.assertIn('нахлёст', page.notice.lower())
        with self.assertRaises(ValueError):
            page.evaluate(dict(page.inputs, R=101.))
        b.active_role = 'inlet'
        with self.assertRaises(KitError) as failure:
            validate_change(capture(b, self.element), {'B1': 90.})
        self.assertEqual(failure.exception.code, 'SYNC_REQUIRED')
        self.assertFalse(b.saves)
        b.active_role = 'root'
        answer, _, _ = page.evaluate(dict(page.inputs, R=260.))
        self.assertEqual(edit(b, snap, answer).code, 'UPDATED')
        updated = capture(b, self.element)
        self.assertFalse(updated.conflicts)
        self.assertAlmostEqual(updated.actual['R'], 260.)

    def test_partial_save_and_restart(self):
        for event in ('close:sector02','close:root'):
            snap = self.build(3, event.split(':')[1])
            b = self.backend
            b.crash = event
            with self.assertRaises(PowerLoss):
                edit(b, snap, dict(snap.actual, R=410.))
            self.assertIsNotNone(pending(self.folder))
            saved = self.data()
            self.assertNotEqual(self.content, saved)
            restarted = FakeBackend.restart(self.files['outlet'])
            result = resume(restarted, self.folder, lambda msg:True)
            if event == 'close:root':
                self.assertEqual((result.code, result.revision), ('UPDATED', 2))
                self.assertEqual(self.data(), saved)
                self.assertIn('joints', restarted.calls)
            else:
                self.assertEqual((result.code, result.revision), ('RECOVERED', 1))
                self.assertEqual(self.data(), self.content)
            self.assertIsNone(pending(self.folder))
            self.assertEqual(restarted.active_role, 'root')
