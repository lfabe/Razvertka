"""API7 doubles only: one command lease, explicit transitions between kit documents."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from razvertka.composite.files import lock
from razvertka.composite.model import KitError
from razvertka.kompas_v24 import update
from razvertka.kompas_v24.kit_session import KitSession
from razvertka.kompas_v24.session import Launch, SessionError, connect
from tests.duck_cases import records
from tests.test_session import FakeHost, document


class App(NS):
    enabled = True

    @property
    def EnableTaskAccess(self):
        return self.enabled

    @EnableTaskAccess.setter
    def EnableTaskAccess(self, value):
        self.access.append(value)
        self.enabled = value


class Frame:
    def __init__(self, app, doc, hwnd):
        self.app, self.doc, self.hwnd = app, doc, hwnd

    def GetHWND(self):
        return self.hwnd

    @property
    def Active(self):
        return self.app.ActiveDocument is self.doc

    @Active.setter
    def Active(self, value):
        self.app.switches.append(self.hwnd)
        self.app.ActiveDocument = self.doc


class KitSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.host = FakeHost()
        self.app = self.host.app = App(**vars(self.host.app), access=[], switches=[], Documents=Mock(),
                                      ExecuteKompasCommand=Mock(), IsKompasCommandEnable=Mock(return_value=True))
        root, children = records()
        self.paths = {l.role: self.folder/l.file for l in root.links}
        self.paths['root'] = self.folder/children['left'].root_file
        self.docs = {r: self.make(r, i, record) for i, (r, record) in
                     enumerate(dict(children, root=root).items())}
        self.doc = self.app.ActiveDocument = self.docs['left']
        self.path = self.paths['left']
        self.request = Launch('edit', 123, 10, 20, uuid4(), 30)
        self.session = self.enterContext(connect(self.request, backend=self.host))
        self.enterContext(patch.object(update, 'WindowsCom', return_value=NS(query=lambda d, name: d)))
        self.kit = KitSession(self.session, read_envelope=lambda d: d.record)

    def make(self, role, i, record):
        doc = document(30+i, 20+i, kind=5 if role == 'root' else 4)
        frame = Frame(self.app, doc, 20+i)
        doc.DocumentFrames.Item = lambda n: frame
        doc.PathName = str(self.paths[role])
        doc.record = record
        doc.Application = self.app
        doc.Changed = doc.UndoContainer = doc.IsActiveProcessRunning = False
        doc.EnableUndo = True
        doc.Close, doc.Save, doc.SaveAs = Mock(), Mock(), Mock()
        return doc

    def bind(self, role='left'):
        return self.kit.bind(role, self.docs[role], self.paths[role])

    def test_save_as(self):
        h = self.kit.bind('left', self.doc, self.path)
        self.doc.PathName = str(self.path.with_name('Копия.m3d'))
        with self.assertRaises(SessionError):
            self.kit.assert_bound(h)

    def test_recovery_checks_paths_and_dirty_neighbour_before_reading_records(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        backend = KitBackend(self.kit)
        self.app.Documents.Count = 4
        self.app.Documents.Item.side_effect = list(self.docs.values()).__getitem__
        self.kit._read = Mock(side_effect=AssertionError('ordinary routing'))
        self.assertEqual(backend.recovery_entry(self.paths), 'left')
        self.docs['middle'].Changed = True
        with self.assertRaises(KitError):
            backend.recovery_entry(self.paths)
        self.kit._read.assert_not_called()
        for doc in self.docs.values():
            doc.Close.assert_not_called()
            doc.Save.assert_not_called()

    def test_pending_marker_precedes_normal_part_record_parsing(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        self.path.write_bytes(b'part')
        (self.folder/'.razvertka-pending.json').write_bytes(b'broken')
        self.kit._read = Mock(side_effect=AssertionError('record read too early'))
        with self.assertRaises(KitError) as caught, KitBackend(self.kit).inspecting():
            self.fail()
        self.assertEqual(caught.exception.code, 'RECOVERY_REQUIRED')
        self.kit._read.assert_not_called()

    def test_recovery_validates_all_open_roles_before_closing_any(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        backend = KitBackend(self.kit)
        self.app.Documents.Count = 4
        self.app.Documents.Item.side_effect = list(self.docs.values()).__getitem__
        journal = NS(folder=self.folder, files=self.paths, check_restart=Mock(), complete=True)
        def reject(role, value):
            if role == 'right':
                raise KitError('MISMATCH', 'wrong member')
        with self.assertRaisesRegex(KitError, 'wrong member'), backend.recovering(journal, reject):
            self.fail()
        for doc in self.docs.values():
            doc.Close.assert_not_called()
        self.assertTrue(self.app.EnableTaskAccess)

    def test_mixed_clean_windows_checked_individually_during_recovery(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        backend = KitBackend(self.kit)
        self.app.Documents.Count = 4
        self.app.Documents.Item.side_effect = list(self.docs.values()).__getitem__
        self.doc.record = replace(self.doc.record, revision=2)
        journal = NS(folder=self.folder, files=self.paths, check_restart=Mock(), complete=True)
        order = ['right', 'middle', 'right', None]
        def close(mode):
            self.assertEqual(mode, 0)
            self.app.Documents.Count -= 1
            self.app.ActiveDocument = self.docs.get(order.pop(0))
            return True
        for doc in self.docs.values():
            doc.Close.side_effect = close
        def check(role, record):
            self.assertEqual(record, self.docs[role].record)
        with backend.recovering(journal, check):
            self.assertEqual(self.app.Documents.Count, 0)
        self.assertEqual(self.app.access, [False, True])

    def test_edit_may_only_discard_its_own_mutation(self):
        h = self.bind()
        with self.kit.exclusive(self.folder):
            self.doc.Changed = True
            with self.assertRaises(SessionError):
                self.kit.retire_edit(h)
            self.doc.Close.assert_not_called()
            self.doc.Changed = False
            self.kit.begin_mutation(h, self.doc.record)
            self.doc.Changed = True
            self.doc.Close.side_effect = lambda mode: setattr(self.app, 'ActiveDocument', None) or True
            self.kit.retire_edit(h)
            self.doc.Close.assert_called_once_with(0)
            self.doc.Save.assert_not_called()

    def test_external_assembly_prevents_edit_before_closing(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        for r in self.docs:
            self.bind(r)
        other = self.make('root', 10, None)
        other.PathName = str(self.folder/'Другая сборка.a3d')
        self.app.Documents.Count = 5
        self.app.Documents.Item.side_effect = [*self.docs.values(), other].__getitem__
        with self.kit.exclusive(self.folder), self.assertRaises(KitError):
            KitBackend(self.kit).prepare_edit(self.paths)
        for doc in (*self.docs.values(), other):
            doc.Close.assert_not_called()

    def test_unrelated_part_revealed_after_close_never_becomes_an_edit_target(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        for r in self.docs:
            self.bind(r)
        other = self.make('left', 10, None)
        other.PathName = str(self.folder/'Другая деталь.m3d')
        other.Changed = True
        self.app.Documents.Count = 5
        self.app.Documents.Item.side_effect = [*self.docs.values(), other].__getitem__

        def close(mode):
            self.assertEqual(mode, 0)
            self.app.Documents.Count -= 1
            self.app.ActiveDocument = other
            return True

        for doc in self.docs.values():
            doc.Close.side_effect = close
        with self.kit.exclusive(self.folder):
            KitBackend(self.kit).prepare_edit(self.paths)
            self.assertEqual(self.app.Documents.Count, 1)
            self.assertIs(self.app.ActiveDocument, other)
            original = other.identity
            other.identity = object()
            with self.assertRaises(SessionError):
                self.kit.reopen('root')
            self.app.Documents.Open.assert_not_called()
            other.identity = original
        other.Close.assert_not_called()
        other.Save.assert_not_called()

    def test_switch_between_part_and_assembly_and_back(self):
        h = self.bind()
        other = self.bind('root')
        self.assertIs(self.kit.activate('root'), other)
        other.assert_current()
        self.kit.return_to('left')
        self.assertIs(self.app.ActiveDocument, self.doc)
        h.assert_current()
        self.assertEqual(self.app.switches, [23, 20])
        self.assertEqual(self.host.calls.count('attach'), 1)
        self.assertEqual(self.host.calls.count('lock'), 1)
        self.session.assert_current()

    def test_interactive_route_cannot_bypass_part_guard(self):
        self.session.close()
        root = self.app.ActiveDocument = self.docs['root']
        req = replace(self.request, reference=33, frame_hwnd=23)
        with self.assertRaisesRegex(SessionError, 'NOT_PART'):
            connect(req, backend=self.host)
        with connect(req, backend=self.host, interactive=True) as routed:
            kit = KitSession(routed, read_envelope=lambda d: d.record)
            kit.bind('root', root, self.paths['root']).assert_current()
            with self.assertRaisesRegex(SessionError, 'NOT_PART'):
                routed.assert_current()

    def test_foreign_assembly_role_uuid_or_duplicate_rejected(self):
        self.bind()
        doc = self.docs['root']
        doc.record = replace(doc.record, instance=str(uuid4()))
        with self.assertRaises(SessionError):
            self.bind('root')
        with self.assertRaises(SessionError):
            self.kit.bind('right', self.doc, self.path)
        with self.assertRaises(SessionError):
            self.kit.bind('root', self.doc, self.path)
        self.assertEqual(self.app.switches, [])

    def test_second_command_busy_until_outer_release(self):
        self.bind()
        with self.kit.exclusive(self.folder):
            with self.assertRaisesRegex(SessionError, 'BUSY'):
                connect(self.request, backend=self.host)
            with self.assertRaises(KitError):
                with lock(self.folder):
                    self.fail()
            self.assertEqual(self.app.access, [False])
        self.assertTrue(self.host.busy)
        self.session.close()
        self.assertEqual(self.host.calls.count('release'), 1)
        self.assertEqual(self.app.access, [False, True])

    def test_unexpected_tab_even_if_bound_cannot_be_adopted(self):
        left, other = self.bind(), self.bind('right')
        self.app.ActiveDocument = other.document
        for action in (left.assert_current, other.assert_current,
                       lambda: self.kit.return_to('left'), lambda: self.bind('middle')):
            with self.assertRaises(SessionError):
                action()
        self.assertFalse(self.app.switches)
        self.assertTrue(self.host.busy)

    def test_replaced_document_with_same_path_frame_and_reference(self):
        h = self.bind()
        self.app.ActiveDocument = self.make('left', 0, self.doc.record)
        with self.assertRaises(SessionError):
            h.assert_current()
        with self.assertRaises(SessionError):
            self.kit.bind('left', self.app.ActiveDocument, self.path)

    def test_stale_target_is_not_activated(self):
        self.bind()
        doc = self.bind('middle').document
        for field, value in (('ReadOnly', True), ('Reference', 52), ('DocumentType', 5),
                             ('identity', object()), ('PathName', str(self.path)),
                             ('IsActiveProcessRunning', True), ('UndoContainer', True)):
            previous = getattr(doc, field)
            setattr(doc, field, value)
            with self.subTest(field=field), self.assertRaises(SessionError):
                self.kit.activate('middle')
            setattr(doc, field, previous)
        doc.DocumentFrames.Item(0).hwnd += 10
        with self.assertRaises(SessionError):
            self.kit.activate('middle')
        self.assertFalse(self.app.switches)

    def test_wrong_process_thread_and_closed_lease(self):
        h = self.bind()
        with ThreadPoolExecutor(max_workers=1) as pool, self.assertRaises(SessionError):
            pool.submit(h.assert_current).result()
        self.host.pid = 321
        with self.assertRaisesRegex(SessionError, 'WRONG_PROCESS'):
            h.assert_current()
        self.assertTrue(self.host.busy)
        self.session.close()
        with self.assertRaisesRegex(SessionError, 'SESSION_CLOSED'):
            h.assert_current()

    def test_busy_document_or_input_not_owned_is_untouched(self):
        h = self.bind()
        for target, field, blocked in ((self.doc, 'UndoContainer', True), (self.doc, 'EnableUndo', False),
                                       (self.doc, 'IsActiveProcessRunning', True),
                                       (self.doc, 'ReadOnly', True), (self.app, 'enabled', False)):
            old = getattr(target, field)
            setattr(target, field, blocked)
            with self.subTest(field=field), self.assertRaises(SessionError):
                with self.kit.exclusive(self.folder):
                    self.fail()
            setattr(target, field, old)
        with self.assertRaises(SessionError):
            with update._exclusive(h):
                self.fail()
        self.assertEqual(self.app.access, [])

    def test_failure_in_middle_releases_input_once_and_keeps_outer_mutex(self):
        self.bind()
        self.bind('middle')
        with self.assertRaisesRegex(RuntimeError, 'fault'):
            with self.kit.exclusive(self.folder):
                for role in ('left', 'middle'):
                    h = self.kit.activate(role)
                    with update._exclusive(h) as (app, native):
                        self.assertIs(native, h.document)
                        self.assertFalse(app.EnableTaskAccess)
                        if role == 'middle':
                            raise RuntimeError('fault')
                self.fail()
        self.assertTrue(self.host.busy)
        self.assertEqual(self.app.access, [False, True])
        with lock(self.folder):
            self.kit.return_to('left')

    def test_switch_inside_change_does_not_undo_or_close_foreign_document(self):
        h = self.bind()
        foreign = self.docs['right']
        with self.assertRaises(update.UpdateError) as failure:
            with self.kit.exclusive(self.folder), update._exclusive(h) as (app, native):
                with update._undo_group(h, app, native, None, lambda: True) as mark:
                    mark()
                    self.app.ActiveDocument = foreign
                    raise RuntimeError('fault')
        self.assertEqual(failure.exception.code, 'RECOVERY_UNVERIFIED')
        self.app.ExecuteKompasCommand.assert_not_called()
        for doc in (foreign, self.doc):
            doc.Close.assert_not_called()
            doc.Save.assert_not_called()
            doc.SaveAs.assert_not_called()
        self.assertEqual(self.app.access, [False, True])

    def test_changed_neighbour_before_lock_blocks_edit(self):
        self.bind()
        self.bind('middle')
        self.docs['middle'].PathName = str(self.folder/'other.m3d')
        with self.assertRaises(SessionError):
            with self.kit.exclusive(self.folder):
                self.fail()
        self.assertFalse(self.app.access)

    def test_create_needs_reserved_directory_and_explicit_add_result(self):
        self.session.close()
        self.app.ActiveDocument = None
        req = replace(self.request, mode='create', reference=0, frame_hwnd=0)
        with connect(req, backend=self.host) as session:
            kit = KitSession(session)
            with self.assertRaises(KitError):
                with kit.exclusive(self.folder/'not-reserved'):
                    self.fail()
            fresh = self.docs['middle']
            fresh.PathName = ''
            self.app.Documents.Add.return_value = fresh
            with kit.exclusive(self.folder):
                with self.assertRaises(SessionError):
                    kit.create('middle')
            fresh.Close.assert_not_called()
            self.assertEqual(self.app.access, [False, True])

    def test_no_adoption_of_unsaved_part_without_membership(self):
        self.doc.PathName = ''
        kit = KitSession(self.session)
        kit.bind('left', self.doc, None)
        with self.assertRaises(SessionError):
            with kit.exclusive(self.folder):
                self.fail()

    def test_close_requires_current_clean_verified_window(self):
        h = self.bind()
        other = self.bind('middle')
        with self.assertRaises(SessionError):
            self.kit.close(h)
        with self.kit.exclusive(self.folder):
            self.doc.Changed = True
            with self.assertRaises(SessionError):
                self.kit.close(h)
            with self.assertRaises(SessionError):
                self.kit.close(other)
            self.doc.Changed = False
        self.doc.Close.assert_not_called()
        other.document.Close.assert_not_called()

    def test_reopen_requires_same_membership_and_invalidates_old_handle(self):
        h = self.bind()
        self.path.write_bytes(b'part')
        doc = self.make('left', 10, self.doc.record)

        def close(option):
            self.assertEqual(option, 0)
            self.app.ActiveDocument = None
            return True

        def reopen(path, visible, readonly):
            self.assertEqual((path, visible, readonly), (str(self.path), True, False))
            self.app.ActiveDocument = doc
            return doc

        self.app.Documents.Open.side_effect = reopen
        self.doc.Close.side_effect = close
        with self.kit.exclusive(self.folder):
            self.kit.close(h)
            fresh = self.kit.reopen('left')
            fresh.assert_current()
            with self.assertRaises(SessionError):
                h.assert_current()
            self.assertIs(fresh.document, doc)
            self.assertEqual(self.host.calls.count('attach'), 1)

    def test_reopen_rejects_different_uuid_even_if_the_frame_was_reused(self):
        h = self.bind()
        self.path.write_bytes(b'part')
        other = self.make('left', 0, records()[1]['left'])

        def close(option):
            self.app.ActiveDocument = None
            return True

        def reopen(*args):
            self.app.ActiveDocument = other
            return other

        self.app.Documents.Open.side_effect = reopen
        self.doc.Close.side_effect = close
        with self.assertRaisesRegex(SessionError, 'UNVERIFIED_LINK'):
            with self.kit.exclusive(self.folder):
                self.kit.close(h)
                self.kit.reopen('left')
        other.Close.assert_not_called()
        other.Save.assert_not_called()
        self.assertEqual(self.app.access, [False, True])

    def test_switch_between_undo_availability_and_execution(self):
        h = self.bind()

        def switch(cmd):
            self.app.ActiveDocument = self.docs['right']
            return True

        self.app.IsKompasCommandEnable.side_effect = switch
        with self.assertRaises(update.UpdateError):
            with self.kit.exclusive(self.folder), update._exclusive(h) as (app, native):
                with update._undo_group(h, app, native, None, lambda: True) as mark:
                    mark()
                    raise RuntimeError('fault')
        self.app.ExecuteKompasCommand.assert_not_called()

    def test_wrong_new_role_does_not_change_the_working_folder(self):
        self.bind()
        with self.assertRaises(SessionError):
            with self.kit.exclusive(self.folder.parent):
                self.fail()
        self.assertEqual(self.app.access, [])

    def test_stale_envelope_and_open_child_operation_stop_before_first_change(self):
        self.bind()
        doc = self.bind('middle').document
        doc.IsActiveProcessRunning = True
        with self.assertRaises(SessionError):
            with self.kit.exclusive(self.folder):
                self.fail()
        doc.IsActiveProcessRunning = False
        doc.record = replace(doc.record, revision=2)
        with self.assertRaises(SessionError):
            with self.kit.exclusive(self.folder):
                self.fail()
        self.assertEqual(self.app.access, [])

    def test_create_can_start_on_an_unrelated_tab(self):
        self.session.close()
        req = replace(self.request, mode='create')
        with connect(req, backend=self.host) as session:
            kit = KitSession(session)

            def add(kind, visible):
                self.assertTrue(visible)
                doc = self.docs['middle' if kind == 4 else 'root']
                doc.PathName = ''
                self.app.ActiveDocument = doc
                return doc

            self.app.Documents.Add.side_effect = add
            with kit.exclusive(self.folder):
                h = kit.create('middle')
                h.assert_current()
                with update._exclusive(h):
                    self.assertFalse(self.app.EnableTaskAccess)
                root = kit.create('root')
                root.assert_current()
                kit.return_to('middle')
                h.assert_current()
            self.doc.Close.assert_not_called()
            self.doc.Save.assert_not_called()
            self.assertEqual(self.app.access, [False, True])

    def test_close_created_member_returns_only_to_original_entry(self):
        self.session.close()
        doc = self.docs['middle']
        path = self.paths['middle']
        with connect(replace(self.request, mode='create'), backend=self.host) as session:
            kit = KitSession(session, read_envelope=lambda d: d.record)

            def add(*args):
                doc.PathName = ''
                self.app.ActiveDocument = doc
                return doc

            def close(option):
                self.app.ActiveDocument = self.doc
                return True

            self.app.Documents.Add.side_effect = add
            doc.Close.side_effect = close
            with kit.exclusive(self.folder):
                h = kit.create('middle')
                path.write_bytes(b'new')
                doc.PathName = str(path)
                kit.close(kit.accept_created(h, path))
            self.doc.Close.assert_not_called()
            self.doc.Save.assert_not_called()

    def test_finish_runs_after_restoring_input_while_locked(self):
        self.bind()
        done = []
        def finish():
            self.assertTrue(self.app.EnableTaskAccess)
            with self.assertRaises(KitError), lock(self.folder):
                self.fail()
            done.append(True)

        with self.kit.exclusive(self.folder, on_success=finish):
            self.assertFalse(done)
        self.assertEqual(done, [True])
        with self.assertRaises(RuntimeError):
            with self.kit.exclusive(self.folder, on_success=finish):
                raise RuntimeError('failure')
        self.assertEqual(done, [True])

    def test_original_window_must_be_identified_first(self):
        with self.assertRaises(SessionError):
            self.bind('middle')
        self.assertFalse(self.app.switches)

    def test_only_declared_path_can_be_opened_from_root(self):
        self.bind()
        self.bind('root')
        self.paths['middle'].write_bytes(b'part')
        unknown = self.folder/'copy.m3d'
        unknown.write_bytes(b'part')

        def open_doc(path, visible, readonly):
            self.assertEqual(path, str(self.paths['middle']))
            self.app.ActiveDocument = self.docs['middle']
            return self.app.ActiveDocument

        self.app.Documents.Open.side_effect = open_doc
        with self.kit.exclusive(self.folder):
            self.kit.activate('root')
            with self.assertRaises(SessionError):
                self.kit.open('middle', unknown)
            self.app.Documents.Open.assert_not_called()
            h = self.kit.open('middle', self.paths['middle'])
            h.assert_current()
            self.kit.return_to('left')
        self.assertEqual(self.app.Documents.Open.call_count, 1)

    def test_early_standalone_check_cannot_release_mutex_in_kit(self):
        self.bind()
        self.bind('middle')
        with self.kit.exclusive(self.folder):
            h = self.kit.activate('middle')
            with self.assertRaises(SessionError):
                self.session.assert_current()
            self.assertTrue(self.host.busy)
            h.assert_current()

    def test_child_with_wrong_local_revision_is_not_accepted_by_root(self):
        self.bind()
        self.bind('root')
        c = self.docs['middle'].record
        self.docs['middle'].record = replace(c, record=replace(c.record, revision=2))
        with self.assertRaises(SessionError):
            self.bind('middle')

    def test_neighbour_with_unsaved_changes_blocks_the_whole_operation(self):
        self.bind()
        neighbour = self.bind('middle').document
        neighbour.Changed = True
        self.doc.Changed = True
        with self.assertRaisesRegex(SessionError, 'UNSAVED') as err:
            with self.kit.exclusive(self.folder):
                self.fail()
        self.assertIn(str(neighbour.PathName), str(err.exception))
        self.assertIn(str(self.doc.PathName), str(err.exception))
        self.assertIn('охраните', str(err.exception))
        self.assertEqual(self.app.access, [])

    def test_member_cannot_activate_another_during_local_undo(self):
        h = self.bind()
        self.bind('middle')
        with self.kit.exclusive(self.folder), update._exclusive(h) as (app, native):
            with update._undo_group(h, app, native, None, lambda: True) as mark:
                mark()
                with self.assertRaisesRegex(SessionError, 'BUSY'):
                    self.kit.activate('middle')
        self.assertFalse(self.app.switches)
        self.assertFalse(native.UndoContainer)
        self.assertEqual(self.app.access, [False, True])

    def test_open_returning_dirty_tab_does_not_authorize_edit(self):
        self.bind()
        self.bind('root')
        path = self.paths['middle']
        path.write_bytes(b'part')
        target = self.docs['middle']
        target.Changed = True

        def existing(*args):
            self.app.ActiveDocument = target
            return target

        self.app.Documents.Open.side_effect = existing
        with self.assertRaisesRegex(SessionError, 'UNSAVED'):
            with self.kit.exclusive(self.folder):
                self.kit.open('middle', path)
        target.Save.assert_not_called()
        target.Close.assert_not_called()
        self.assertEqual(self.app.access, [False, True])

    def test_idle_neighbour_record_replaced_before_activation(self):
        self.bind()
        doc = self.bind('middle').document
        doc.record = records()[1]['middle']
        with self.assertRaisesRegex(SessionError, 'UNVERIFIED_LINK'):
            self.kit.activate('middle')
        self.assertFalse(self.app.switches)

    def test_access_restoration_failure_invalidates_command_and_releases_folder(self):
        self.bind()
        original = App.EnableTaskAccess

        def fail(app, value):
            if value:
                raise RuntimeError('disconnected')
            original.fset(app, value)

        with patch.object(App, 'EnableTaskAccess', original.setter(fail)):
            with self.assertRaises(update.UpdateError) as failure:
                with self.kit.exclusive(self.folder):
                    pass
        self.assertEqual(failure.exception.code, 'RECOVERY_UNVERIFIED')
        self.assertTrue(self.kit.recovery_unverified)
        self.assertFalse(self.session._kit_active)
        with lock(self.folder):
            self.assertTrue(self.host.busy)


    def test_inspection_from_part_reuses_open_windows_and_returns_to_origin(self):
        from razvertka.kompas_v24.kit_backend import KitBackend
        for path in self.paths.values():
            path.write_bytes(b'verified')
        opened = [self.doc, self.docs['right']]
        self.app.Documents.Item.side_effect = opened.__getitem__
        self.app.Documents.Count = len(opened)

        def open_known(path, visible, readonly):
            role = next(r for r, p in self.paths.items() if str(p) == path)
            self.assertIn(role, ('root', 'middle'))
            doc = self.docs[role]
            opened.append(doc)
            self.app.Documents.Count = len(opened)
            self.app.ActiveDocument = doc
            return doc

        self.app.Documents.Open.side_effect = open_known
        backend = KitBackend(self.kit)
        for i in range(2):
            with backend.inspecting() as (origin, path):
                self.assertEqual((origin, path), ('left', self.path))
                for role in ('left', 'root', 'right', 'middle'):
                    self.assertEqual(backend.envelope(role, self.paths[role]), self.docs[role].record)
            self.assertIs(self.app.ActiveDocument, self.doc)
        self.assertEqual(self.app.Documents.Open.call_count, 2)
        self.assertEqual(self.app.access, [False, True, False, True])
        for doc in self.docs.values():
            doc.Close.assert_not_called()
            doc.Save.assert_not_called()
        self.docs['right'].PathName = str(self.folder/'moved.m3d')
        with self.assertRaises(SessionError), backend.inspecting():
            self.fail()
