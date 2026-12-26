"""Recovery has no surviving session, handles or in-memory copy of the model."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.files import lock
from razvertka.composite.inspect import capture
from razvertka.composite.journal import pending, _stamp
from razvertka.composite.model import KitError
from razvertka.composite.recovery import resume
from razvertka.elements.transition_02.adapter import Duck
from tests.duck_cases import nominal
from tests.kit_fake import FakeBackend, PowerLoss


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(TemporaryDirectory())
        self.parent = Path(self.temp).resolve()
        self.setup_kit('Утка')

    def setup_kit(self, name):
        self.backend = FakeBackend()
        create(self.backend, Duck(), nominal(), self.parent, name)
        self.files = dict(self.backend.paths)
        self.folder = self.files['root'].parent
        self.initial = self.hashes()
        self.before = capture(self.backend, Duck())

    def hashes(self):
        return {r: _stamp(p)['sha256'] for r,p in self.files.items()}

    def crash(self, event, entry='root'):
        self.backend.crash = event
        with self.assertRaises(PowerLoss):
            edit(self.backend, self.before, dict(self.before.actual, B2=42.))
        self.restarted = FakeBackend.restart(self.files[entry])

    def crash_after_write_before_saved(self, role):
        self.crash('written:'+role)

    def test_unknown_hash_after_crash(self):
        self.crash_after_write_before_saved('middle')
        hashes = self.hashes()
        out = resume(self.restarted, self.folder, lambda _: True)
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertEqual(self.hashes(), hashes)
        self.assertIsNotNone(pending(self.folder))
        message = ' '.join(out.warnings)
        for text in ('saving', str(self.files['middle']), str(out.backup), str(pending(self.folder).path)):
            self.assertIn(text, message)

    def test_explicit_d05(self):
        from probes.v24 import duck_trial
        with patch('probes.v24.duck_d05.run_d05', return_value=0) as run:
            self.assertEqual(duck_trial.main(['D05']), 0)
            run.assert_called_once_with()

    def test_absent_journal_needs_no_write_access_or_document_parsing(self):
        with patch('razvertka.composite.recovery.lock', side_effect=PermissionError('read only')):
            self.assertIsNone(resume(None, self.folder, self.fail))

    def test_changed_journal_between_prompt_and_resume_blocks_close(self):
        self.crash('close:left')
        journal = pending(self.folder)
        original = self.hashes()
        def overwrite(_):
            journal.path.write_bytes(b'conflict')
            return True
        out = resume(self.restarted, self.folder, overwrite)
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertNotIn('discard', self.restarted.calls)
        self.assertEqual(self.hashes(), original)
        self.assertEqual(journal.path.read_bytes(), b'conflict')

    def test_partial_known_writes_from_every_entry(self):
        for i, role in enumerate(('left','middle','right','root')):
            with self.subTest(role=role):
                if i:
                    self.setup_kit('Утка '+str(i))
                self.crash('save:'+role, role)
                ask = Mock(return_value=True)
                out = resume(self.restarted, self.folder, ask)
                self.assertEqual(out.code, 'RECOVERED', out)
                ask.assert_called_once()
                self.assertEqual(out.revision, 1)
                self.assertEqual(self.hashes(), self.initial)
                self.assertEqual(self.restarted.active_role, 'root')
                self.assertIsNone(pending(self.folder))
                self.assertIsNone(resume(self.restarted, self.folder, ask))
                self.assertFalse(self.restarted.saves)
                with lock(self.folder):
                    pass

    def test_cancel_retains_journal_and_blocks_normal_edit(self):
        self.crash('close:middle','left')
        hashes = self.hashes()
        out = resume(self.restarted, self.folder, lambda _: False)
        self.assertEqual(out.code, 'CANCELLED')
        self.assertEqual(hashes, self.hashes())
        self.assertEqual(pending(self.folder).phase, 'saved')
        self.assertNotIn('discard', self.restarted.calls)
        self.assertEqual(resume(FakeBackend.restart(self.files['right']), self.folder,
                                lambda _: True).code, 'RECOVERED')

    def test_all_saved_verify_geometry_and_accept_revision(self):
        self.crash('close:root', 'right')
        hashes = self.hashes()
        out = resume(self.restarted, self.folder, self.fail)
        self.assertEqual((out.code, out.revision), ('UPDATED',2), out)
        self.assertEqual(hashes, self.hashes())
        self.assertIsNone(pending(self.folder))
        self.assertIn('joints', self.restarted.calls)
        self.assertEqual(self.restarted.measured['middle'].B, 42.)
        self.assertEqual(self.restarted.active_role, 'root')

    def test_complete_but_unverifiable_result_is_not_published(self):
        self.crash('close:root')
        hashes = self.hashes()
        for label in ('reopen', 'joints', 'release'):
            b = FakeBackend.restart(self.files['middle'])
            b.fail = label
            out = resume(b, self.folder, lambda _: False)
            self.assertEqual(out.code, 'RECOVERY_REQUIRED', out)
            self.assertEqual(hashes, self.hashes())
            self.assertIsNotNone(pending(self.folder))

    def test_trusted_complete_set_with_failed_joint_can_be_restored_by_choice(self):
        self.crash('close:root')
        self.restarted.fail = 'joints'
        ask = Mock(return_value=True)
        out = resume(self.restarted, self.folder, ask)
        ask.assert_called_once()
        self.assertIn('joints', ask.call_args.args[0])
        self.assertEqual(out.code, 'RECOVERED', out)
        self.assertEqual(self.hashes(), self.initial)

    def test_foreign_owner_is_not_overwritten_even_if_hash_was_acknowledged(self):
        self.substitute_left()
        self.crash('close:left', 'left')
        hashes = self.hashes()
        out = resume(self.restarted, self.folder, lambda _: True)
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertEqual(self.hashes(), hashes)
        self.assertNotIn('discard', self.restarted.calls)

    def substitute_left(self):
        from dataclasses import replace
        from uuid import uuid4
        from razvertka.composite.records import dump
        b = self.backend
        def substitute():
            forged = replace(b.records['left'], parent=str(uuid4()))
            self.files['left'].write_text(dump(forged), encoding='utf-8')
        b.hooks['written:left'] = substitute

    def test_closed_substitute_never_replaced_from_another_tab(self):
        self.substitute_left()
        self.crash('close:middle', 'right')
        hashes = self.hashes()
        out = resume(self.restarted, self.folder, lambda _: True)
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertEqual(self.hashes(), hashes)
        self.assertIn(str(self.files['left']), ' '.join(out.warnings))
        self.assertIsNotNone(pending(self.folder))

    def test_immediate_rollback_checks_closed_substitute(self):
        self.substitute_left()
        hashes = {}
        self.backend.hooks['close:middle'] = lambda: hashes.update(self.hashes())
        self.backend.fail = 'save:right'
        out = edit(self.backend, self.before, dict(self.before.actual, B2=42.))
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertEqual(self.hashes(), hashes)
        self.assertIsNotNone(pending(self.folder))

    def test_verify_all_owners_before_any_replacement(self):
        from dataclasses import replace
        from uuid import uuid4
        from razvertka.composite.records import dump
        def swap_last():
            wrong = replace(self.backend.records['right'], parent=str(uuid4()))
            self.files['right'].write_text(dump(wrong), encoding='utf-8')
        self.backend.hooks['written:right'] = swap_last
        self.crash('close:right', 'left')
        hashes = self.hashes()
        result = resume(self.restarted, self.folder, lambda _: True)
        self.assertEqual(result.code, 'RECOVERY_REQUIRED')
        self.assertEqual(self.hashes(), hashes)

    def test_competing_change_during_confirmation(self):
        self.crash('close:left')
        def confirm(_):
            self.files['right'].write_bytes(b'changed by another user')
            return True
        hashes = self.hashes()
        out = resume(self.restarted, self.folder, confirm)
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertEqual(self.files['right'].read_bytes(), b'changed by another user')
        self.assertEqual(self.hashes()['left'], hashes['left'])

    def test_owner_dirty_and_wrong_entry(self):
        self.crash('close:middle')
        hashes = self.hashes()
        for reason in ('external', 'dirty', 'other'):
            b = FakeBackend.restart(self.files['root'])
            if reason == 'external':
                b.external = True
            elif reason == 'dirty':
                b.dirty.add('middle')
            else:
                b.entry = self.folder/'other.m3d'
            out = resume(b, self.folder, lambda _: True)
            self.assertEqual(out.code, 'RECOVERY_REQUIRED')
            self.assertEqual(hashes, self.hashes())
            self.assertNotIn('discard', b.calls)

    def test_damaged_backup_or_journal(self):
        self.crash('close:middle')
        hashes = self.hashes()
        j = pending(self.folder)
        for path in (j.backup/self.files['right'].name, j.path):
            path.write_bytes(b'bad')
            out = resume(self.restarted, self.folder, self.fail)
            self.assertEqual(out.code, 'RECOVERY_REQUIRED')
            self.assertEqual(self.hashes(), hashes)
            self.assertTrue(j.path.exists())
            self.assertIn(str(path), ' '.join(out.warnings))

    def test_repeated_failure_during_restore(self):
        import os
        self.crash('close:right')
        original_replace = os.replace
        replaced = []
        def fail_after_first(src, dst):
            original_replace(src, dst)
            if dst in self.files.values():
                replaced.append(src)
                raise PowerLoss()
        with patch('razvertka.composite.journal.os.replace', fail_after_first), self.assertRaises(PowerLoss):
            resume(self.restarted, self.folder, lambda _: True)
        self.assertEqual(len(replaced), 1)
        self.assertEqual(replaced[0].parent, self.before.backup)
        self.assertEqual(pending(self.folder).phase,'restoring')
        out = resume(FakeBackend.restart(self.files['right']), self.folder, lambda _: True)
        self.assertEqual(out.code, 'RECOVERED', out)
        self.assertEqual(self.initial, self.hashes())
        self.assertIsNone(pending(self.folder))

    def test_restored_reopen_failure_then_retry(self):
        self.crash('close:right')
        self.restarted.fail = 'reopen'
        out = resume(self.restarted, self.folder, lambda _: True)
        self.assertEqual(out.code, 'RECOVERY_REQUIRED')
        self.assertEqual(pending(self.folder).phase, 'restored')
        self.assertEqual(self.initial, self.hashes())
        out = resume(FakeBackend.restart(self.files['left']), self.folder, self.fail)
        self.assertEqual(out.code, 'RECOVERED', out)

    def test_incomplete_create_is_isolated(self):
        b = FakeBackend()
        b.crash = 'close:middle'
        with self.assertRaises(PowerLoss):
            create(b, Duck(), nominal(), self.parent, 'Новый')
        path = b.paths['left']
        saved = path.read_bytes()
        out = resume(FakeBackend.restart(path), path.parent, self.fail)
        self.assertEqual(out.code, 'INCOMPLETE', out)
        self.assertEqual(pending(path.parent).phase, 'incomplete')
        self.assertEqual(saved, path.read_bytes())

    def test_complete_create_is_verified(self):
        b = FakeBackend()
        b.crash = 'close:root'
        with self.assertRaises(PowerLoss):
            create(b, Duck(), nominal(), self.parent, 'Новый')
        path = b.paths['middle']
        out = resume(FakeBackend.restart(path), path.parent, self.fail)
        self.assertEqual(out.code, 'CREATED', out)
        self.assertIsNone(pending(path.parent))
