from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from razvertka.composite.create import create
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.records import dump
from razvertka.composite.recovery import resume
from razvertka.composite.repair import inspect_break, repair
from razvertka.elements.transition_02.adapter import Duck
from tests.duck_cases import nominal
from tests.kit_fake import FakeBackend, PowerLoss


class Model(FakeBackend):
    """The native tree survives damage to the plug-in's IDs."""
    def broken_ids(self, role, value):
        if role == 'root':
            return [l.role for l in value.links if l.occurrence not in self.parts.values()]
        return [k for k,v in value.record.features.items() if v not in self.features[role].values()]

    def selected(self, missing):
        return self.choice

    def check_file(self, root, role, path):
        if path != self.paths[role]:
            raise KitError('UNVERIFIED_LINK', 'Не тот файл')

    def placements(self, root):
        if {l.role:l.occurrence for l in root.links} != self.parts:
            raise KitError('UNVERIFIED_LINK', 'Не то вхождение')
        return super().placements(root)

    def read_state(self, role, digest, projected=None):
        if role != 'root' and (projected or self.records[role]).record.features != self.features[role]:
            raise KitError('UNVERIFIED_MEMBER', 'Не те зависимости')
        return super().read_state(role, digest)


class RepairTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.b = b = Model()
        create(b, Duck(), nominal(), Path(temp.name).resolve(), 'Утка')
        b.saves.clear()
        self.root = b.records['root']
        b.parts = {l.role:l.occurrence for l in self.root.links}
        b.features = {r:b.records[r].record.features for r in b.parts}
        self.folder = b.paths['root'].parent
        b.choice = b.parts['left']
        self.damage(occurrence='lost')

    def store(self, role, value):
        self.b.records[role] = value
        self.b.paths[role].write_text(dump(value), encoding='utf-8')

    def damage(self, **changes):
        left, *rest = self.root.links
        self.store('root', replace(self.root, links=(replace(left, **changes), *rest)))

    def operation(self):
        self.store('root', self.root)
        child = self.b.records['left']
        self.b.active_role = 'left'
        self.b.choice = child.record.features['slopeCut']
        record = replace(child.record, features=dict(child.record.features, slopeCut='lost'))
        self.store('left', replace(child, record=record))

    def run_repair(self, confirm=lambda _: True):
        return repair(self.b, inspect_break(self.b), self.b.choice, confirm)

    def test_reject_same_type_neighbor(self):
        self.b.choice = self.b.parts['right']
        with self.assertRaises(KitError):
            self.run_repair()
        self.assertEqual(self.b.saves, [])

    def test_repair_occurrence_only(self):
        missing = inspect_break(self.b)
        self.assertEqual((missing.kind, missing.role), ('occurrence', 'left'))
        result = self.run_repair()
        self.assertEqual(result.code, 'LINK_REPAIRED')
        after = capture(self.b, Duck())
        self.assertEqual(after.root, replace(self.root, revision=2))
        self.assertEqual(self.b.rebuilt, [])
        self.assertTrue(all(c.record.revision == 1 for c in after.children.values()))
        self.assertIsNone(pending(self.folder))
        with self.assertRaises(KitError):
            inspect_break(self.b)

    def test_operation_preserves_local_revision(self):
        self.operation()
        missing = inspect_break(self.b)
        self.assertEqual((missing.kind, missing.feature), ('operation', 'slopeCut'))
        self.assertEqual(self.run_repair().code, 'LINK_REPAIRED')
        after = capture(self.b, Duck())
        self.assertEqual(after.children['left'].record.features, self.b.features['left'])
        self.assertEqual(after.children['left'].record.revision, 1)
        self.assertEqual(after.root, replace(self.root, revision=2))

    def test_unrelated_feature_or_duplicate(self):
        self.operation()
        for choice in ('foreign', self.b.features['left']['profile']):
            self.b.choice = choice
            with self.assertRaises(KitError):
                self.run_repair()
        self.assertFalse(self.b.saves)

    def test_cancel(self):
        self.assertEqual(self.run_repair(lambda _: False).code, 'CANCELLED')
        self.assertFalse(self.b.saves)
        self.assertFalse(list(self.folder.parent.glob('*.backup-*')))

    def test_multiple_missing_links(self):
        self.operation()
        self.damage(occurrence='lost')
        with self.assertRaises(KitError):
            inspect_break(self.b)
        self.assertFalse(self.b.saves)

    def test_changed_folder_identity_even_with_equal_hashes(self):
        missing = inspect_break(self.b)
        with patch('razvertka.composite.repair._identity', return_value=[0, 0]):
            with self.assertRaises(KitError):
                repair(self.b, missing, self.b.choice, lambda _: True)
        self.assertFalse(self.b.saves)

    def test_selection_does_not_authorize_another_candidate(self):
        with self.assertRaises(KitError):
            repair(self.b, inspect_break(self.b), 'forged', lambda _: True)
        self.assertFalse(self.b.saves)

    def test_file_appears_during_confirmation(self):
        self.damage(file='старое.m3d')
        self.b.choice = self.b.paths['left']
        def conflict(_):
            (self.folder/'старое.m3d').write_bytes(b'other')
            return True
        with self.assertRaises(KitError):
            self.run_repair(conflict)
        self.assertFalse(self.b.saves)

    def test_change_selection_during_confirmation(self):
        def change(_):
            self.b.choice = 'other'
            return True
        with self.assertRaises(KitError):
            self.run_repair(change)
        self.assertFalse(self.b.saves)

    def test_changed_geometry(self):
        self.b.extend_left(10.)
        with self.assertRaises(KitError):
            self.run_repair()
        self.assertFalse(self.b.saves)

    def test_missing_file_or_wrong_folder(self):
        self.damage(file='старое.m3d')
        path = self.b.paths['left']
        other = self.folder.parent/path.name
        other.write_bytes(path.read_bytes())
        for p in (other, self.b.paths['right'], self.folder/'нет.m3d'):
            self.b.choice = p
            with self.assertRaises(KitError):
                self.run_repair()
        self.assertFalse(self.b.saves)
        self.b.choice = path
        self.assertEqual(self.run_repair().code, 'LINK_REPAIRED')
        self.assertEqual(self.b.records['root'], replace(self.root, revision=2))

    def test_rollback_to_original_break(self):
        self.operation()
        old = inspect_break(self.b)
        self.b.fail = 'save:root'
        self.assertEqual(self.run_repair().code, 'RECOVERED')
        self.assertEqual(inspect_break(self.b), old)
        self.assertIsNone(pending(self.folder))

    def test_restart(self):
        for stop, code in [('close:left','RECOVERED'), ('close:root','LINK_REPAIRED')]:
            with self.subTest(stop=stop):
                self.b.crash = stop
                with self.assertRaises(PowerLoss):
                    self.run_repair()
                new = Model.restart(self.b.paths['root'])
                new.parts, new.features = self.b.parts, self.b.features
                self.assertEqual(resume(new, self.folder, lambda _: True).code, code)
                self.assertIsNone(pending(self.folder))
                self.b = new
                new.choice = new.parts['left']

    def test_restart_completed_operation_repair(self):
        self.operation()
        self.b.crash = 'close:root'
        with self.assertRaises(PowerLoss):
            self.run_repair()
        new = Model.restart(self.b.paths['left'])
        new.parts, new.features = self.b.parts, self.b.features
        self.assertEqual(resume(new, self.folder, lambda _: True).code, 'LINK_REPAIRED')
        self.assertEqual(new.records['left'].record.features, self.b.features['left'])

    def test_restart_does_not_accept_changed_sketch_with_same_main_dimensions(self):
        self.b.crash = 'close:root'
        with self.assertRaises(PowerLoss):
            self.run_repair()
        new = Model.restart(self.b.paths['root'])
        new.parts, new.features = self.b.parts, self.b.features
        new.traces['left'] = ('different outline',)
        result = resume(new, self.folder, lambda _: False)
        self.assertEqual(result.code, 'RECOVERY_REQUIRED')
        self.assertIsNotNone(pending(self.folder))

    def test_restart_during_file_repair(self):
        self.damage(file='старое.m3d')
        self.b.choice = self.b.paths['left']
        self.b.crash = 'close:middle'
        with self.assertRaises(PowerLoss):
            self.run_repair()
        new = Model.restart(self.b.paths['root'])
        new.parts, new.features = self.b.parts, self.b.features
        self.assertEqual(resume(new, self.folder, lambda _: True).code, 'RECOVERED')
        self.assertEqual(inspect_break(new).expected, 'старое.m3d')
