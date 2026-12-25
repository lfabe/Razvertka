"""File-only checks. No CAD, COM, or user documents."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from razvertka.composite.files import file_set, lock
from razvertka.composite.journal import Journal, backup_path, pending
from razvertka.composite.model import KitError


SUFFIXES = dict(left='левое звено', middle='среднее звено', right='правое звено')


class KitFilesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.files = file_set(self.parent, 'Утка 01', SUFFIXES)
        self.folder = self.files['root'].parent
        self.assertFalse(self.folder.exists())
        self.folder.mkdir()
        for role, path in self.files.items():
            path.write_bytes(role.encode())
        self.snapshot = dict(instance=str(uuid4()), revision=3, origin='middle',
                             states={'middle': [1, 'отверстие', False]})

    def hashes(self):
        return {r: hashlib.sha256(p.read_bytes()).hexdigest() for r, p in self.files.items()}

    def begin(self, **kwargs):
        return Journal.begin(self.files, 'edit', self.snapshot, **kwargs)

    @staticmethod
    def save(j, role):
        j.intent(role)
        j.files[role].write_bytes(('new-'+role).encode())
        j.saved(role)

    def test_partial_save(self):
        before = self.hashes()
        j = self.begin()
        self.save(j, 'left')
        pending(self.folder).restore_files()
        self.assertEqual(self.hashes(), before)
        reopened = pending(self.folder)
        self.assertEqual(reopened.phase, 'restored')
        self.assertEqual(reopened.snapshot, self.snapshot)
        self.assertEqual(reopened.files, self.files)
        reopened.finish()
        self.assertIsNone(pending(self.folder))
        self.assertTrue(list(j.backup.glob('*.json')))

    def test_path_preview_and_invalid_windows_names(self):
        self.assertEqual(self.files['left'].name, 'Утка 01 — левое звено.m3d')
        self.assertEqual(self.files['root'].name, 'Утка 01.a3d')
        for name in ('Утка 01', 'утка 01', '..', '', '.', 'bad.', 'name ', 'COM1.log',
                     'NUL', 'con', 'LPT2', r'C:\tmp', '../X', 'stream:abc', str(self.folder)):
            with self.subTest(name=name), self.assertRaises(KitError):
                file_set(self.parent, name, SUFFIXES)
        for suffix in ('ЛЕВОЕ ЗВЕНО', r'..\X', 'name.', 'y:alt'):
            with self.assertRaises(KitError):
                file_set(self.parent, 'Утка', dict(SUFFIXES, middle=suffix))
        self.assertEqual(list(self.parent.iterdir()), [self.folder])

    def test_mixed_folders_and_other_file_names(self):
        for path in (self.parent/'other.m3d', self.files['right'], self.folder/'..'/'other.m3d',
                     self.folder/'wrong.a3d', self.folder/'relative:stream.m3d'):
            with self.subTest(path=path), self.assertRaises(KitError):
                Journal.begin(dict(self.files, left=path), 'edit', self.snapshot)
        self.assertIsNone(pending(self.folder))

    def test_folder_lock_released_on_exception_and_process_exit(self):
        with self.assertRaisesRegex(RuntimeError, 'interrupted'):
            with lock(self.folder):
                with self.assertRaises(KitError):
                    with lock(self.folder):
                        self.fail()
                raise RuntimeError('interrupted')
        script = ('import os,sys\nfrom pathlib import Path\n'
                  'from razvertka.composite.files import lock\n'
                  'with lock(Path(sys.argv[1])): os._exit(7)')
        result = subprocess.run([sys.executable, '-B', '-c', script, str(self.folder)], timeout=20)
        self.assertEqual(result.returncode, 7)
        with lock(self.folder):
            self.assertIsNone(pending(self.folder))
        self.assertEqual(set(self.folder.iterdir()), set(self.files.values()))

    def test_backup_space_and_copy_failure(self):
        before = self.hashes()
        with patch('shutil.disk_usage', return_value=shutil.disk_usage(self.parent)._replace(free=0)):
            with self.assertRaises(KitError):
                self.begin()
        with patch('shutil.copyfileobj', side_effect=OSError('disk full')):
            with self.assertRaises(KitError):
                self.begin()
        with patch('shutil.copyfileobj', return_value=None):
            with self.assertRaises(KitError):
                self.begin()
        self.assertEqual(self.hashes(), before)
        self.assertIsNone(pending(self.folder))

    def test_confirmed_backup_and_successful_edit(self):
        before = self.hashes()
        backup = backup_path(self.folder)
        self.assertFalse(backup.exists())
        self.assertEqual(backup.parent, self.parent)
        j = self.begin(backup=backup)
        self.assertEqual(j.backup, backup)
        self.assertEqual(j.snapshot, self.snapshot)
        self.snapshot['states'].clear()
        self.assertTrue(j.snapshot['states'])
        with self.assertRaises(KitError):
            self.begin()
        for role in (*SUFFIXES, 'root'):
            self.save(j, role)
        complete = pending(self.folder)
        self.assertEqual(complete.saved_hashes, self.hashes())
        complete.finish()
        self.assertIsNone(pending(self.folder))
        self.assertIsNone(pending(backup))
        for role, path in self.files.items():
            self.assertEqual(hashlib.sha256((backup/path.name).read_bytes()).hexdigest(), before[role])
        with self.assertRaises(KitError):
            self.begin(backup=backup)

    def test_interruption_after_intent(self):
        before = self.hashes()
        j = self.begin()
        self.save(j, 'left')
        j.intent('middle')
        pending(self.folder).restore_files()
        self.assertEqual(self.hashes(), before)

    def test_unknown_hash_after_crash(self):
        j = self.begin()
        self.save(j, 'left')
        j.intent('middle')
        self.files['middle'].write_bytes(b'unknown')
        state = self.hashes()
        restarted = pending(self.folder)
        for action in (lambda: restarted.saved('middle'), restarted.restore_files, restarted.finish):
            with self.assertRaises(KitError):
                action()
        self.assertEqual(self.hashes(), state)
        self.assertEqual(pending(self.folder).phase, 'saving')

    def test_tampered_backup_or_destination_stops_before_first_replacement(self):
        j = self.begin()
        self.save(j, 'left')
        self.save(j, 'middle')
        for last in (j.backup/self.files['root'].name, self.files['root'], self.files['middle']):
            data = last.read_bytes()
            last.write_bytes(b'unexpected')
            before = self.hashes()
            with self.subTest(last=last), self.assertRaises(KitError):
                pending(self.folder).restore_files()
            self.assertEqual(self.hashes(), before)
            last.write_bytes(data)
        (j.backup/self.files['root'].name).unlink()
        with self.assertRaises(KitError):
            pending(self.folder).restore_files()
        self.assertIsNotNone(pending(self.folder))

    def test_restart_during_restore(self):
        before = self.hashes()
        j = self.begin()
        for role in ('left', 'middle', 'right'):
            self.save(j, role)
        replace = os.replace
        writes = []

        def interrupt(src, dst):
            if Path(dst) in self.files.values():
                writes.append(Path(dst))
                if len(writes) == 2:
                    raise OSError('interrupted')
            replace(src, dst)

        with patch('os.replace', side_effect=interrupt), self.assertRaises(KitError):
            j.restore_files()
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[0].read_bytes(), (j.backup/writes[0].name).read_bytes())
        self.assertNotEqual(self.hashes(), before)
        restarted = pending(self.folder)
        self.assertEqual(restarted.phase, 'restoring')
        restarted.restore_files()
        self.assertEqual(self.hashes(), before)
        self.assertIsNotNone(pending(self.folder))

    def test_no_false_finish_stale_handle_or_out_of_order_ack(self):
        j = self.begin()
        stale = pending(self.folder)
        with self.assertRaises(KitError):
            j.saved('left')
        j.intent('left')
        for action in (lambda: j.intent('middle'), lambda: j.saved('middle'), j.finish,
                       lambda: stale.intent('right'), stale.restore_files):
            with self.assertRaises(KitError):
                action()
        self.files['left'].write_bytes(b'new')
        j.saved('left')
        with self.assertRaises(KitError):
            j.finish()

    def test_torn_or_redirected_journal(self):
        j = self.begin()
        self.save(j, 'left')
        before = self.hashes()
        valid = j.path.read_bytes()
        data = json.loads(valid)
        for raw in (b'{', b'{}', b'[]', b'{"phase":1,"phase":2}', b'\xff',
                    json.dumps(dict(data, folder=str(self.parent))).encode(),
                    json.dumps(dict(data, backup='../outside')).encode()):
            j.path.write_bytes(raw)
            with self.assertRaises(KitError):
                pending(self.folder)
        j.path.write_bytes(valid)
        other = self.parent/'Вторая'
        other.mkdir()
        (other/j.path.name).write_bytes(valid)
        with self.assertRaises(KitError):
            pending(other)
        self.assertEqual(self.hashes(), before)

    def test_invalid_snapshot(self):
        for changes in (dict(instance='bad'), dict(revision=True), dict(origin='foreign'),
                        dict(value=float('inf')), dict(value=object())):
            with self.subTest(changes=changes), self.assertRaises(KitError):
                Journal.begin(self.files, 'edit', dict(self.snapshot, **changes))
        self.assertIsNone(pending(self.folder))

    def test_create_reserves_name_and_isolates_incomplete_set(self):
        files = file_set(self.parent, 'Новая', SUFFIXES)
        j = Journal.begin(files, 'create', self.snapshot)
        self.assertIsNone(j.backup)
        with self.assertRaises(KitError):
            Journal.begin(files, 'create', self.snapshot)
        self.save(j, 'left')
        j.intent('middle')
        files['middle'].write_bytes(b'interrupted')
        foreign = j.folder/'user.txt'
        foreign.write_bytes(b'keep')
        reopened = pending(j.folder)
        self.assertEqual(reopened.created, {'left': files['left']})
        with self.assertRaises(KitError):
            reopened.restore_files()
        reopened.isolate()
        self.assertEqual(pending(j.folder).phase, 'incomplete')
        self.assertEqual(foreign.read_bytes(), b'keep')
        self.assertEqual(files['middle'].read_bytes(), b'interrupted')
        with self.assertRaises(KitError):
            pending(j.folder).finish()

    def test_create_complete(self):
        files = file_set(self.parent, 'Новая', SUFFIXES)
        j = Journal.begin(files, 'create', self.snapshot)
        for role in (*SUFFIXES, 'root'):
            self.save(j, role)
        pending(j.folder).finish()
        self.assertEqual(set(j.folder.iterdir()), set(files.values()))
        self.assertIsNone(pending(j.folder))

    def test_read_only_last_document_stops_before_first_write(self):
        j = self.begin()
        self.save(j, 'left')
        self.save(j, 'root')
        state = self.hashes()
        root = self.files['root']
        mode = root.stat().st_mode
        root.chmod(0o444)
        try:
            with self.assertRaises(KitError):
                j.restore_files()
            self.assertEqual(self.hashes(), state)
        finally:
            root.chmod(mode)

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing mode')
    def test_file_held_by_another_reader_blocks_replacement(self):
        j = self.begin()
        self.save(j, 'left')
        self.save(j, 'root')
        state = self.hashes()
        with self.files['root'].open('rb'):
            with self.assertRaises(KitError):
                j.restore_files()
        self.assertEqual(self.hashes(), state)

    def test_reparse_point_or_hard_link_cannot_be_a_document_or_journal(self):
        from types import SimpleNamespace
        import stat
        j = self.begin()
        self.save(j, 'middle')
        expected = self.hashes()
        lstat = Path.lstat
        for selected in (j.path, self.files['root'], j.backup/self.files['left'].name):
            for field, value in (('st_nlink', 2), ('st_file_attributes', stat.FILE_ATTRIBUTE_REPARSE_POINT)):
                def fake(path):
                    if path != selected:
                        return lstat(path)
                    info = lstat(path)
                    attrs = dict(st_mode=info.st_mode, st_nlink=1, st_file_attributes=0)
                    attrs[field] = value
                    return SimpleNamespace(**attrs)
                with self.subTest(path=selected, field=field), patch.object(Path, 'lstat', fake):
                    with self.assertRaises(KitError):
                        pending(self.folder).restore_files()
        self.assertEqual(self.hashes(), expected)

    def test_failed_journal_publish_never_acknowledges_changed_bytes(self):
        j = self.begin()
        j.intent('left')
        self.files['left'].write_bytes(b'changed')
        raw = j.path.read_bytes()
        with patch('os.replace', side_effect=OSError('interrupted')), self.assertRaises(KitError):
            j.saved('left')
        self.assertEqual(j.path.read_bytes(), raw)
        self.files['left'].write_bytes(b'other')
        with self.assertRaises(KitError):
            j.saved('left')
        with self.assertRaises(KitError):
            pending(self.folder).restore_files()
        self.assertEqual(self.files['left'].read_bytes(), b'other')

    def test_damaged_journal_cannot_escape_even_with_recomputed_checksum(self):
        from razvertka.composite.journal import _pack
        j = self.begin()
        data = json.loads(j.path.read_bytes())
        del data['checksum']
        for changes in (dict(backup='../outside'), dict(folder=str(self.parent)),
                        dict(names=dict(data['names'], left='../other.m3d')),
                        dict(names=dict(data['names'], left=data['names']['right'])),
                        dict(phase='unknown'), dict(extra=True)):
            j.path.write_bytes(_pack(dict(data, **changes)))
            with self.subTest(changes=changes), self.assertRaises(KitError):
                pending(self.folder)

    def test_external_file_appearing_during_create_is_not_adopted(self):
        files = file_set(self.parent, 'Другая', SUFFIXES)
        j = Journal.begin(files, 'create', self.snapshot)
        files['right'].write_bytes(b'user')
        with self.assertRaises(KitError):
            j.intent('right')
        self.assertEqual(files['right'].read_bytes(), b'user')
        self.assertEqual(j.created, {})

    def test_replaced_directory_with_same_journal_is_rejected(self):
        j = self.begin()
        original = self.parent/'original'
        self.folder.rename(original)
        shutil.copytree(original, self.folder)
        with self.assertRaises(KitError):
            pending(self.folder)

    def test_backup_is_not_an_editable_working_kit(self):
        j = self.begin()
        copies = {key: j.backup/path.name for key, path in self.files.items()}
        for phase in ('active', 'archived'):
            with self.subTest(phase=phase), self.assertRaises(KitError):
                Journal.begin(copies, 'edit', self.snapshot)
            if phase == 'active':
                j.restore_files()
                j.finish()

    def test_confirmed_backup_name_and_history_belong_to_same_operation(self):
        backup = backup_path(self.folder)
        j = self.begin(backup=backup)
        state = json.loads(j.path.read_bytes())
        self.assertIn(state['operation'].replace('-', ''), backup.name)
        self.save(j, 'left')
        j.restore_files()
        final = j.path.read_bytes()
        j.finish()
        self.assertEqual([p.read_bytes() for p in backup.glob('*.json')], [final])

    def test_process_exit_preserves_only_confirmed_saves(self):
        script = """import json, os, sys
from pathlib import Path
from razvertka.composite.files import lock
from razvertka.composite.journal import Journal
files = {k: Path(v) for k, v in json.loads(sys.argv[1]).items()}
with lock(files['root'].parent):
    j = Journal.begin(files, 'edit', json.loads(sys.argv[2]))
    j.intent('middle')
    files['middle'].write_bytes(b'interrupted')
    if sys.argv[3] == 'saved':
        j.saved('middle')
    os._exit(7)
"""
        before = self.hashes()
        for stage in ('saved', 'saving'):
            result = subprocess.run([sys.executable, '-B', '-c', script,
                                     json.dumps(self.files, default=str), json.dumps(self.snapshot),
                                     stage], timeout=20)
            self.assertEqual(result.returncode, 7)
            with lock(self.folder):
                j = pending(self.folder)
                self.assertEqual(j.phase, stage)
                if stage == 'saved':
                    j.restore_files()
                    self.assertEqual(self.hashes(), before)
                    j.finish()
                else:
                    with self.assertRaises(KitError):
                        j.restore_files()
                    self.assertEqual(self.files['middle'].read_bytes(), b'interrupted')

    def test_reopened_journal_cannot_resume_saving(self):
        j = self.begin()
        self.save(j, 'left')
        with self.assertRaises(KitError):
            pending(self.folder).intent('middle')
        pending(self.folder).restore_files()

    def test_interrupted_finish_only_allows_finishing_again(self):
        j = self.begin()
        for role in (*SUFFIXES, 'root'):
            self.save(j, role)
        final = self.hashes()
        with patch.object(Path, 'unlink', side_effect=OSError('interrupted')), self.assertRaises(KitError):
            j.finish()
        with self.assertRaises(KitError):
            j.intent('left')
        restarted = pending(self.folder)
        with self.assertRaises(KitError):
            restarted.restore_files()
        restarted.finish()
        self.assertIsNone(pending(self.folder))
        self.assertEqual(self.hashes(), final)
