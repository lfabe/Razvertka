"""Creation crosses the same durable file boundary as an interactive command."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from razvertka.catalog import application_catalog
from razvertka.composite.create import create
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.records import load, match
from razvertka.elements.transition_02.adapter import Duck
from tests.duck_cases import nominal
from tests.kit_fake import FakeBackend


class CreationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.folder = self.parent/'Утка'
        self.backend = FakeBackend()

    def build(self):
        return create(self.backend, Duck(), nominal(), self.parent, 'Утка')

    def test_create(self):
        root = create(self.backend, Duck(), nominal(), self.parent, 'Утка')
        self.assertEqual(root.revision, 1)
        self.assertEqual(self.backend.saves, ['left', 'middle', 'right', 'root'])
        self.assertEqual(self.backend.active_role, 'root')
        self.assertEqual(self.backend.calls.count('joints'), 2)
        self.assertLess(self.backend.calls.index('joints'), self.backend.calls.index('save:root'))
        self.assertGreater(self.backend.calls.index('reopen'), self.backend.calls.index('close:root'))
        self.assertEqual(self.backend.calls[-2:], ['joints', 'confirm:root'])
        self.assertEqual(self.backend.warnings, ('ступенька',))
        self.assertIsNone(pending(self.folder))
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {'Утка.a3d', 'Утка — левое звено.m3d', 'Утка — среднее звено.m3d',
                          'Утка — правое звено.m3d'})
        self.assertEqual(load((self.folder/'Утка.a3d').read_text('utf-8')), root)
        children = {l.role: load((self.folder/l.file).read_text('utf-8')) for l in root.links}
        match(root, children)
        self.assertEqual([len(children[r].record.features) for r in ('left', 'middle', 'right')], [4, 7, 4])
        self.assertEqual(len({root.instance, *(x.instance for x in root.links)}), 4)
        self.assertEqual(application_catalog().kind(root.key), 'composite')

    def test_same_name_in_different_parents_is_independent(self):
        a = self.build()
        other = self.parent/'другой'
        other.mkdir()
        b = create(FakeBackend(), Duck(), dict(nominal(), D=196., basis='inner', B2=123.), other, 'Утка')
        self.assertEqual(b.inputs['B2'], 123.)
        self.assertTrue({a.instance, *(l.instance for l in a.links)}.isdisjoint(
                        {b.instance, *(l.instance for l in b.links)}))

    def test_cancel_bad_geometry_and_occupied_name_never_touch_cad(self):
        for path, name, data, code in [(None, 'Утка', nominal(), 'CANCELLED'),
                                       (self.parent, 'Утка', dict(nominal(), B3=360.), 'INVALID_INPUT'),
                                       (self.parent, '../x', nominal(), 'INVALID_PATH')]:
            with self.assertRaises(KitError) as caught:
                create(self.backend, Duck(), data, path, name)
            self.assertEqual(caught.exception.code, code)
            self.assertFalse(list(self.parent.iterdir()))
        self.folder.mkdir()
        sentinel = self.folder/'файл.txt'
        sentinel.write_bytes(b'untouched')
        with self.assertRaises(KitError) as caught:
            self.build()
        self.assertEqual(caught.exception.code, 'EXISTS')
        self.assertEqual(list(self.folder.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b'untouched')
        self.assertFalse(self.backend.calls)

    def test_second_part_failure_is_quarantined_and_cannot_be_retried_over_it(self):
        self.backend.fail = 'close:middle'
        with self.assertRaises(KitError) as caught:
            self.build()
        self.assertIn(str(self.folder), str(caught.exception))
        journal = pending(self.folder)
        self.assertEqual(journal.phase, 'incomplete')
        self.assertEqual(set(journal.created), {'left', 'middle'})
        self.assertNotIn('new:root', self.backend.calls)
        self.assertFalse(self.backend.warnings)
        with self.assertRaises(KitError) as conflict:
            self.build()
        self.assertEqual(conflict.exception.code, 'EXISTS')

    def test_unknown_bytes_between_save_and_acknowledgement_are_not_adopted(self):
        self.backend.fail = 'written:middle'
        with self.assertRaises(KitError):
            self.build()
        journal = pending(self.folder)
        self.assertEqual(set(journal.created), {'left'})
        self.assertTrue(journal.files['middle'].exists())
        self.assertEqual(journal.phase, 'incomplete')

    def test_each_failed_check_keeps_journal(self):
        for fail in ('new:left', 'build:right', 'place', 'joints', 'save:root', 'reopen',
                     'read:middle', 'read:root', 'joints#2', 'confirm:root', 'release'):
            backend = FakeBackend(fail)
            name = fail.replace(':', '-')
            with self.subTest(fail=fail):
                with self.assertRaises(KitError):
                    create(backend, Duck(), nominal(), self.parent, name)
                self.assertEqual(pending(self.parent/name).phase, 'incomplete')
                self.assertFalse(backend.warnings)
                if fail == 'joints':
                    self.assertNotIn('root', backend.saves)

    def test_changed_assembly_or_child_on_reopen_cannot_pass(self):
        for role in ('root', 'left'):
            backend = FakeBackend()
            def changed(value):
                if role == 'root':
                    return replace(value, inputs=dict(value.inputs, B1=16.))
                return replace(value, record=replace(value.record, revision=2))
            backend.transform[role] = changed
            with self.subTest(role=role), self.assertRaises(KitError):
                create(backend, Duck(), nominal(), self.parent, role)
            self.assertEqual(pending(self.parent/role).phase, 'incomplete')

    def test_foreign_file_is_preserved(self):
        foreign = self.folder/'чужой.txt'
        self.backend.hooks['confirm:root'] = lambda: foreign.write_bytes(b'keep')
        with self.assertRaises(KitError):
            self.build()
        self.assertEqual(foreign.read_bytes(), b'keep')
        self.assertEqual(pending(self.folder).phase, 'incomplete')

    def test_v24_temporary_marker_only_while_root_is_open(self):
        from types import SimpleNamespace
        import stat
        from razvertka.composite.files import inspect_path
        def inspect(path, **kw):
            info = inspect_path(path, **kw)
            if path == marker:
                return SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_HIDDEN |
                                       stat.FILE_ATTRIBUTE_READONLY)
            return info
        for name, temporary in [('Утка', '~$Утка.a3~'), ('Утка12', '~$Утка12.a3~'),
                                ('Утка123', '~$тка123.a3~'), ('Утка1234', '~$ка1234.a3~'),
                                ('Утка12345678', '~$ка12345678.a3~')]:
            backend = FakeBackend()
            marker = self.parent/name/temporary
            backend.hooks['confirm:root'] = lambda: marker.write_bytes(b'CAD')
            with self.subTest(name=name), patch('razvertka.composite.journal.inspect_path', side_effect=inspect):
                create(backend, Duck(), nominal(), self.parent, name)
                self.assertEqual(marker.read_bytes(), b'CAD')
                self.assertIsNone(pending(self.parent/name))

    def test_ordinary_file_named_like_a_temporary_marker_is_preserved(self):
        marker = self.folder/'~$Утка.a3~'
        self.backend.hooks['confirm:root'] = lambda: marker.write_bytes(b'keep')
        with self.assertRaises(KitError):
            self.build()
        self.assertEqual(marker.read_bytes(), b'keep')

    def test_hashes_are_checked_before_opening_and_before_completion(self):
        for phase in ('close:root', 'confirm:root'):
            folder = self.parent/phase.split(':')[0]
            backend = FakeBackend()
            def tamper():
                next(folder.glob('*.m3d')).write_bytes(b'other')
            backend.hooks[phase] = tamper
            with self.assertRaises(KitError):
                create(backend, Duck(), nominal(), self.parent, folder.name)
            self.assertEqual(pending(folder).phase, 'incomplete')
            if phase == 'close:root':
                self.assertNotIn('reopen', backend.calls)


class BackendTests(unittest.TestCase):
    def test_save_as_never_overwrites_a_file_or_uses_a_different_folder(self):
        from unittest.mock import Mock
        from razvertka.kompas_v24.kit_backend import KitBackend
        with TemporaryDirectory() as folder:
            parent = Path(folder).resolve()
            kit = Mock(_folder=parent, _exclusive=True)
            h = kit.activate.return_value
            h.expected_path = None
            h.document.PathName = ''
            backend = KitBackend(kit)
            path = parent/'a.m3d'
            path.write_bytes(b'keep')
            for target in (path, parent.parent/'x.m3d', parent/'wrong.a3d'):
                with self.assertRaises(KitError):
                    backend.save('left', target)
            h.document.SaveAs.assert_not_called()
            self.assertEqual(path.read_bytes(), b'keep')

    def test_explicit_trial_entry(self):
        from probes.v24 import duck_trial
        with patch('probes.v24.duck_d03.run_d03', return_value=0) as run:
            self.assertEqual(duck_trial.main(['D03']), 0)
        run.assert_called_once_with()
