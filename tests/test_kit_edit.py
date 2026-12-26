from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.elements.transition_02.adapter import Duck
from tests.duck_cases import nominal
from tests.kit_fake import FakeBackend


class EditTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.backend = b = FakeBackend()
        create(b, Duck(), nominal(), Path(temp.name).resolve(), 'Утка')
        b.saves.clear()
        b.calls.clear()
        b.active_role = 'middle'
        self.middle = capture(b, Duck())
        self.original = self.contents()

    def contents(self):
        return {p.name: p.read_bytes() for p in self.backend.paths.values()}

    def root(self):
        self.backend.active_role = 'root'
        return capture(self.backend, Duck())

    def test_one_angle(self):
        result = edit(self.backend, self.middle, dict(self.middle.actual, B2=42.))
        self.assertEqual(self.backend.rebuilt, ['middle'])
        self.assertEqual(self.backend.saves, ['left','middle','right','root'])
        self.assertEqual(result.revision, self.middle.root.revision + 1)
        self.assertEqual(self.backend.active_role, 'middle')
        self.assertEqual(result.code, 'UPDATED')
        self.assertEqual(result.backup, self.middle.backup)
        self.assertIsNone(pending(self.middle.files['root'].parent))
        for name, data in self.original.items():
            self.assertEqual((result.backup/name).read_bytes(), data)
        after = capture(self.backend, Duck())
        self.assertEqual(after.actual['B2'], 42.)
        for role, child in after.children.items():
            old = self.middle.children[role].record
            self.assertEqual(child.revision, 2)
            self.assertEqual(child.record.revision, 1+(role == 'middle'))
            self.assertEqual(child.record.features, old.features)
            self.assertEqual(child.record.instance, old.instance)
        self.assertEqual(after.placements, self.middle.placements)

    def test_last_save_failure_restores_all_including_manual_drift(self):
        self.backend.extend_left(10.)
        before = self.root()
        self.backend.fail = 'save:root'
        result = edit(self.backend, before, dict(before.actual, H=350.))
        self.assertEqual(result.code, 'RECOVERED')
        self.assertEqual(result.revision, 1)
        self.assertEqual(self.contents(), self.original)
        self.assertEqual(before.serializable(), self.root().serializable())
        self.assertIsNone(pending(before.files['root'].parent))

    def test_forgery_dirty_stale_or_external_owner_before_backup(self):
        b = self.backend
        for failure in ('forged','dirty','stale','owner'):
            with self.subTest(failure=failure):
                values = dict(self.middle.actual, B2=50.)
                if failure == 'forged':
                    values['B3'] = 10.
                if failure == 'dirty':
                    b.dirty.add('left')
                if failure == 'stale':
                    b.traces['right'] = (10.,)
                b.external = failure == 'owner'
                with self.assertRaises(KitError):
                    edit(b, self.middle, values)
                b.dirty.clear()
                b.traces.clear()
                self.assertFalse(self.middle.backup.exists())
                self.assertFalse(b.saves)
                self.assertEqual(b.active_role, 'middle')

    def test_unchanged_roundoff(self):
        result = edit(self.backend, self.middle, dict(self.middle.actual, B2=90.+1e-12))
        self.assertEqual((result.code, result.revision, result.backup), ('UNCHANGED', 1, None))
        self.assertEqual(self.backend.active_role, 'middle')
        self.assertIn('joints', self.backend.calls)
        self.assertFalse(self.middle.backup.exists())
        self.assertFalse(self.backend.saves)

    def test_disk_change_between_close_and_backup_is_not_adopted(self):
        b = self.backend
        close = b.prepare_edit
        def changed(files):
            close(files)
            files['right'].write_bytes(b'other process')
        with patch.object(b, 'prepare_edit', changed), self.assertRaises(KitError):
            edit(b, self.middle, {'B2': 43.})
        self.assertFalse(self.middle.backup.exists())
        self.assertEqual(b.paths['right'].read_bytes(), b'other process')
        self.assertNotIn('reopen', b.calls)
        self.assertFalse(b.saves)

    def test_member_cannot_implicitly_rebuild_a_neighbour(self):
        self.backend.change('right', basis='inner', D=196.)
        snap = capture(self.backend, Duck())
        with self.assertRaises(KitError) as exc:
            edit(self.backend, snap, {'B2': 45.})
        self.assertEqual(exc.exception.code, 'SYNC_REQUIRED')
        self.assertFalse(snap.backup.exists())

    def test_inadequate_space_returns_focus_without_writing(self):
        with patch('razvertka.composite.journal.shutil.disk_usage') as disk:
            disk.return_value.free = 0
            with self.assertRaises(KitError):
                edit(self.backend, self.middle, {'B2': 43.})
        self.assertEqual(self.backend.active_role, 'middle')
        self.assertEqual(self.contents(), self.original)
        self.assertFalse(self.middle.backup.exists())
        self.assertFalse(self.backend.saves)

    def test_rollback_after_unverified_joint_on_reopen(self):
        b = self.backend
        b.fail = 'joints#2'
        result = edit(b, self.middle, {'B2': 41.})
        self.assertEqual(result.code, 'RECOVERED')
        self.assertEqual(b.saves, ['left', 'middle', 'right', 'root'])
        self.assertEqual(self.contents(), self.original)
        self.assertEqual(b.active_role, 'middle')

    def test_first_member_failure_before_any_save_never_replaces_originals(self):
        b = self.backend
        b.fail = 'build:left'
        inode = {r: p.stat().st_ino for r,p in b.paths.items()}
        result = edit(b, self.root(), dict(nominal(), D=212.))
        self.assertEqual(result.code, 'RECOVERED')
        self.assertEqual({r: p.stat().st_ino for r,p in b.paths.items()}, inode)
        self.assertFalse(b.saves)
        self.assertEqual(self.contents(), self.original)

    def test_input_release_failure_retains_recovery_information(self):
        self.backend.fail = 'release'
        result = edit(self.backend, self.middle, {'B2': 40.})
        self.assertEqual(result.code, 'RECOVERY_REQUIRED')
        self.assertEqual(pending(self.middle.files['root'].parent).phase, 'saved')
        self.assertEqual(result.backup, self.middle.backup)

    def test_unexpected_replacement_is_not_opened_or_rolled_back(self):
        b = self.backend
        path = b.paths['middle']
        b.hooks['close:left'] = lambda: path.write_bytes(b'external')
        result = edit(b, self.middle, {'B2': 41.})
        self.assertEqual(result.code, 'RECOVERY_REQUIRED')
        self.assertEqual(b.saves, ['left'])
        self.assertEqual(path.read_bytes(), b'external')
        self.assertNotIn('open:middle', b.calls)
        self.assertTrue((result.backup/path.name).exists())

    def test_d04_command(self):
        from probes.v24 import duck_trial
        with patch('probes.v24.duck_d04.run_d04', return_value=0) as run:
            self.assertEqual(duck_trial.main(['D04']), 0)
            run.assert_called_once_with()

    def test_only_placement(self):
        self.backend.displace('right')
        before = self.root()
        result = edit(self.backend, before, dict(before.actual))
        self.assertEqual(result.code, 'UPDATED')
        self.assertFalse(self.backend.rebuilt)
        self.assertFalse(self.root().movements)

    def test_unchanged_still_checks_the_joint_and_preserves_the_initiating_tab(self):
        b = self.backend
        def fail():
            raise KitError('PENETRATION', 'Проверьте стык.')
        b.hooks['joints'] = fail
        with self.assertRaises(KitError) as issue:
            edit(b, self.middle, dict(self.middle.actual))
        self.assertEqual(issue.exception.code, 'PENETRATION')
        self.assertEqual(b.active_role, 'middle')
        self.assertFalse(self.middle.backup.exists())
        self.assertFalse(b.saves)

    def test_submillimetre_penetration_is_an_explicit_assembly_change(self):
        from dataclasses import replace
        from razvertka.composite.inspect import validate_change
        b = self.backend
        pose = b.poses['left']
        n = Duck().prepare(nominal()).joints[0].normal
        b.poses['left'] = replace(pose, origin=tuple(c+.0005*d for c,d in zip(pose.origin, n)))
        b.active_role = 'right'
        member = capture(b, Duck())
        with self.assertRaises(KitError) as error:
            validate_change(member, {'B3':42.})
        self.assertEqual(error.exception.code, 'SYNC_REQUIRED')
        assembly = self.root()
        self.assertEqual(assembly.movements, ('left',))
        self.assertEqual(edit(b, assembly, dict(assembly.actual)).code, 'UPDATED')
        self.assertFalse(self.root().movements)

    def test_keep_foreign_error(self):
        b = self.backend
        b.foreign['left'] = ((77,'Отверстие',False,True,0,()),)
        before = self.root()
        def invalid():
            b.foreign['left'] = ((77,'Отверстие',False,False,32,()),)
        b.hooks['build:left'] = invalid
        result = edit(b, before, dict(before.actual, D=210.))
        self.assertEqual(result.code, 'UPDATED')
        self.assertTrue(any(all(word in w for word in ('Отверстие','32',b.paths['left'].name))
                            for w in result.warnings))
        self.assertAlmostEqual(self.root().actual['D'], 210.)

    def test_missing_foreign_operation_rolls_back(self):
        b = self.backend
        b.foreign['left'] = ((77,'Вырез',False,False,32,()),)
        before = self.root()
        b.hooks['build:left'] = lambda: b.foreign.clear()
        result = edit(b, before, dict(before.actual, H=325.))
        self.assertEqual(result.code, 'RECOVERED')
        self.assertEqual(self.root().foreign, before.foreign)

    def test_unacknowledged_write_left_for_recovery(self):
        b = self.backend
        b.fail = 'written:middle'
        result = edit(b, self.middle, {'B2': 45.})
        self.assertEqual(result.code, 'RECOVERY_REQUIRED')
        self.assertIsNotNone(pending(b.paths['left'].parent))
        self.assertNotEqual(self.original, self.contents())
        self.assertEqual(result.backup, self.middle.backup)
        self.assertIn(str(result.backup), ' '.join(result.warnings))

    def test_failed_restoration_verification_keeps_journal(self):
        b = self.backend
        b.fail = 'save:root'
        b.hooks['reopen'] = lambda: b.traces.update(left=(99.,))
        result = edit(b, self.middle, {'B2': 42.})
        self.assertEqual(result.code, 'RECOVERY_REQUIRED')
        self.assertEqual(pending(b.paths['root'].parent).phase, 'restored')
        self.assertEqual(self.original, self.contents())
