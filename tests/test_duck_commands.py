"""Command integration using the same catalogue as D07, without Tk or COM."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from razvertka import commands, workflow
from razvertka.catalog import application_catalog
from razvertka.composite.create import create
from razvertka.composite.inspect import capture
from razvertka.composite.model import Outcome
from razvertka.composite.records import dump
from razvertka.elements.transition_02.adapter import Duck
from tests.catalog_cases import READY
from tests.duck_cases import nominal
from tests.kit_fake import FakeBackend
from tests.test_kit_repair import Model


class DuckCommands(unittest.TestCase):
    def setUp(self):
        self.catalog = application_catalog()
        self.duck = Duck()
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.backend = FakeBackend()
        self.doc = NS(DocumentType=5, PathName='', Name='Утка.a3d')
        self.session = NS(document=self.doc, assert_current=Mock(), _check=Mock())
        self.enterContext(patch.object(commands, 'connect', return_value=nullcontext(self.session)))
        self.factory = self.enterContext(patch('razvertka.composite.commands.backend_for',
                                               return_value=self.backend))
        self.read = self.enterContext(patch('razvertka.composite.commands.read_envelope'))
        self.ask = Mock()
        self.report = Mock()

    def execute(self, mode='edit'):
        return commands.execute(NS(mode=mode), self.ask, self.report, catalog=self.catalog)

    def existing(self, role='root'):
        b = self.backend
        create(b, self.duck, nominal(), self.parent, 'Утка')
        b.saves.clear()
        b.active_role = role
        self.doc.DocumentType = 5 if role == 'root' else 4
        self.doc.Name = b.paths[role].name
        self.doc.PathName = str(b.paths[role])
        self.read.return_value = b.records[role]

    def test_member_fields(self):
        self.assertEqual(self.catalog.kind('transition.02'), 'composite')
        self.assertEqual(self.catalog.kind('cone.02'), 'part')
        self.assertEqual(self.duck.editable_fields('right'), ('B3',))
        self.assertEqual(tuple(e.key for e in application_catalog().list_ready()), READY)
        self.assertEqual(tuple(e.form().key for e in self.catalog.list_ready()), READY)
        with self.assertRaises(ValueError):
            self.catalog.register_composite(self.duck)
        with self.assertRaises(ValueError):
            application_catalog().register_composite(NS(key='x', group='g', title='t', algorithm=1))

    def test_cancel_before_create(self):
        for answers in ([None], [(self.duck.key, nominal(), False), None],
                        [(self.duck.key, nominal(), False), (self.parent, 'Утка'), False]):
            self.ask.side_effect = answers
            self.assertEqual(self.execute('create').code, 'CANCELLED')
            self.assertEqual(list(self.parent.iterdir()), [])
        self.assertEqual(self.backend.calls, [])

    def test_create_paths_and_result(self):
        self.ask.side_effect = [(self.duck.key, dict(nominal(), B1='12,5'), False),
                                (self.parent, 'Утка'), True]
        result = self.execute('create')
        self.assertEqual(result.code, 'CREATED', result.message)
        self.assertTrue(result.warning)
        self.assertIn('ступенька', result.message)
        self.assertNotIn('Сохраните её', result.message)
        self.assertEqual(self.backend.records['root'].inputs['B1'], 12.5)
        for path in self.backend.paths.values():
            self.assertIn(str(path), self.ask.call_args.args[1])
            self.assertIn(str(path), self.report.call_args.args[1].splitlines())

    def test_cancel_before_update(self):
        self.existing()
        self.ask.side_effect = [(self.duck.key, dict(nominal(), H=325.), False), False]
        self.assertEqual(self.execute().code, 'CANCELLED')
        message = self.ask.call_args.args[1]
        for path in self.backend.paths.values():
            self.assertIn(str(path), message)
        self.assertIn('.backup-', message)
        self.assertFalse(self.backend.saves)
        self.assertEqual(len(list(self.parent.iterdir())), 1)

    def test_update_root(self):
        self.existing()
        self.ask.side_effect = [(self.duck.key, dict(nominal(), H=325.), False), True]
        result = self.execute()
        self.assertEqual(result.code, 'UPDATED', result.message)
        self.assertIn('.backup-', result.message)
        for path in self.backend.paths.values():
            self.assertIn(str(path), self.report.call_args.args[1].splitlines())
        self.assertEqual(self.backend.records['root'].inputs['H'], 325.)

    def test_no_single_part_fallback(self):
        self.existing('right')
        self.ask.side_effect = [(self.duck.key, dict(B3='35,5'), False), True]
        with patch.object(workflow, 'edit') as single, patch.object(workflow, 'inspect') as inspect:
            result = self.execute()
            self.assertEqual(result.code, 'UPDATED', result.message)
            single.assert_not_called()
            inspect.assert_not_called()
        page = self.ask.call_args_list[0].args[1].pages[0]
        self.assertEqual(page.editable, ('B3',))
        self.assertIn('Утка.a3d', page.notice)
        self.assertEqual(self.backend.rebuilt, ['right'])
        self.assertEqual(self.backend.active_role, 'right')

    def test_forged_response(self):
        self.existing('left')
        for answer in [(self.duck.key, dict(nominal(), B3=17.), False),
                       (self.duck.key, dict(B1=10.), True), (self.duck.key, {}, False, ('x',)),
                       ('cone.02', {}, False), ('unknown',), (self.duck.key, None, False)]:
            self.ask.reset_mock()
            self.ask.return_value = answer
            self.assertIn(self.execute().code, ('INVALID_INPUT', 'FORBIDDEN'))
            self.assertEqual(self.ask.call_count, 1)
            self.assertEqual(self.backend.saves, [])

    def test_switch_back_to_cone(self):
        cone = self.catalog.get('cone.02')
        def answer(kind, prompt):
            self.assertEqual(tuple(page.key for page in prompt.pages), READY)
            return cone.key, cone.form().inputs, True
        self.ask.side_effect = answer
        with patch.object(workflow, 'create', return_value=NS(tree=NS(issues=[]))) as single:
            self.assertEqual(self.execute('create').code, 'CREATED')
            single.assert_called_once_with(self.session, cone.key, cone.form().inputs, True)
        self.assertFalse(self.backend.calls)

    def test_standalone_edit_in_extended_catalog(self):
        self.doc.DocumentType = 4
        self.read.return_value = None
        self.ask.return_value = None
        cone = self.catalog.get('cone.02')
        with patch.object(workflow, 'inspect', return_value=NS(
                element=NS(form=lambda m: cone.form()), measurement=NS(unfolded=False))):
            self.assertEqual(self.execute().code, 'CANCELLED')
        self.assertEqual(self.ask.call_args.args[1].pages[0].key, cone.key)

    def test_v1_route_does_not_restrict_folders_without_a_journal(self):
        from razvertka.composite.commands import route_edit
        from razvertka.composite.model import KitError
        self.doc.DocumentType = 4
        self.doc.PathName = r'\\server\share\part.m3d'
        self.read.return_value = None
        with patch.object(Path, 'is_dir', return_value=True), \
                patch.object(Path, 'lstat', side_effect=FileNotFoundError):
            self.assertIsNone(route_edit(self.session, self.catalog, self.ask))
        self.read.assert_called_once()
        with patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'lstat'), \
                self.assertRaises(KitError):
            route_edit(self.session, self.catalog, self.ask)
        self.read.assert_called_once()

    def test_session_diagnostics_for_kit_failures(self):
        from razvertka.kompas_v24.session import SessionError
        self.existing()
        for reason in ('UNSAVED', 'UNVERIFIED_LINK'):
            self.session._check.side_effect = SessionError(reason)
            result = self.execute()
            self.assertEqual(result.code, reason)
            self.assertNotIn('подтвердить сеанс', result.message)
        self.assertFalse(self.backend.saves)

    def test_document_changed_after_destination_confirmation(self):
        from razvertka.kompas_v24.session import SessionError
        def answer(kind, payload):
            if kind == 'form':
                return self.duck.key, nominal(), False
            if kind == 'destination':
                return self.parent, 'Утка'
            self.session.assert_current.side_effect = SessionError('DOCUMENT_CHANGED')
            return True
        self.ask.side_effect = answer
        self.assertEqual(self.execute('create').code, 'DOCUMENT_CHANGED')
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_manual_repair_ends_command(self):
        self.factory.return_value = self.backend = b = Model()
        self.existing()
        root = b.records['root']
        b.parts = {l.role:l.occurrence for l in root.links}
        b.features = {r:b.records[r].record.features for r in b.parts}
        left, *others = root.links
        broken = replace(root, links=(replace(left, occurrence='lost'), *others))
        b.records['root'] = self.read.return_value = broken
        b.paths['root'].write_text(dump(broken), encoding='utf-8')
        b.choice = left.occurrence
        b.choose = lambda missing, prompt: b.choice if prompt(missing.reason) else None
        self.ask.side_effect = [True, True]
        result = self.execute()
        self.assertEqual(result.code, 'LINK_REPAIRED', result.message)
        self.assertEqual([q.args[0] for q in self.ask.call_args_list], ['select', 'repair'])
        self.assertEqual(b.records['root'], replace(root, revision=2))

    def test_wrong_kit_is_not_recovered(self):
        self.existing()
        self.doc.DocumentType = 4
        self.doc.PathName = str(self.backend.paths['root'].parent/'Сосед.m3d')
        self.read.return_value = None
        self.ask.return_value = None
        journal = NS(files=self.backend.paths)
        with patch('razvertka.composite.commands.pending', return_value=journal), \
                patch('razvertka.composite.commands.resume') as resume, \
                patch.object(workflow, 'inspect', return_value=NS(
                    element=Mock(), measurement=NS(unfolded=False))):
            self.assertEqual(self.execute().code, 'CANCELLED')
            resume.assert_not_called()

    def test_reload_cannot_switch_to_standalone(self):
        self.existing('left')
        def answer(kind, payload):
            if kind == 'form':
                return self.duck.key, dict(B1=52.), False
            if kind == 'confirm':
                self.backend.extend_left(10.)
                self.read.return_value = None
            return True
        self.ask.side_effect = answer
        with patch.object(workflow, 'inspect') as single:
            self.assertEqual(self.execute().code, 'UNVERIFIED_LINK')
            single.assert_not_called()
        self.assertFalse(self.backend.saves)

    def test_resume_before_reading_envelope(self):
        self.existing()
        stopped = Outcome('RECOVERED', 1, (), self.parent)
        with patch('razvertka.composite.commands.resume', return_value=stopped):
            self.assertEqual(self.execute().code, 'RECOVERED')
        self.read.assert_not_called()
        self.ask.assert_not_called()

    def test_foreign_assembly(self):
        self.read.return_value = None
        self.assertEqual(self.execute().code, 'UNVERIFIED_LINK')
        self.ask.assert_not_called()

    def test_stale_reloads_without_automatic_write(self):
        self.existing()
        def answer(kind, payload):
            if kind == 'form':
                return (self.duck.key, dict(nominal(), H=330.), False) if self.ask.call_count == 1 else None
            if kind == 'confirm':
                self.backend.extend_left(10.)
            return True
        self.ask.side_effect = answer
        self.assertEqual(self.execute().code, 'CANCELLED')
        self.assertEqual([q.args[0] for q in self.ask.call_args_list], ['form','confirm','reload','form'])
        self.assertFalse(self.backend.saves)

    def test_conflict_requires_explicit_value(self):
        self.existing()
        self.backend.change('left', D=205.)
        page = self.duck.form(capture(self.backend, self.duck))
        self.assertIsNone(page.inputs['D'])
        self.assertIn('205', page.notice)
        self.assertIn('200', page.notice)
        with self.assertRaises(ValueError):
            page.evaluate(page.inputs)
        values, hint, layout = page.evaluate(dict(page.inputs, D='201,5'))
        self.assertEqual(values['D'], 201.5)
        self.assertIn('201,5', hint)
        self.assertEqual(len(layout.members), 3)

    def test_lengths_and_movements(self):
        self.existing()
        self.backend.extend_left(10.)
        page = self.duck.form(capture(self.backend, self.duck))
        self.assertIn('L1', page.notice)
        values, hint, _ = page.evaluate(page.inputs)
        self.assertAlmostEqual(values['L1'], 210.)
        self.assertIn('500', hint)
        self.assertIn('Переместятся', hint)

    def test_block_member_when_sync_required(self):
        self.existing('middle')
        self.backend.extend_left(10.)
        self.assertEqual(self.execute().code, 'SYNC_REQUIRED')
        self.ask.assert_not_called()
