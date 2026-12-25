"""D01 safety and acceptance checks. No COM connection is made here."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from probes.v24.duck_probe import check_session, guard_path, verify_d01


class DuckProbeTests(unittest.TestCase):
    def test_flat_guard(self):
        from probes.v24.duck_probe import require_folded
        require_folded("left", False, False)
        for dirty in (True, False):
            with self.assertRaisesRegex(ValueError, 'Сверните'):
                require_folded("middle", True, dirty)
        with self.assertRaises(ValueError):
            require_folded("right", False, True)

    def test_flat_part_refused_before_inspection(self):
        from probes.v24.duck_probe import Trial
        trial = Trial.__new__(Trial)
        trial.q = lambda doc, interface: SimpleNamespace(TopPart='part')
        trial.unfold = lambda part: SimpleNamespace(Unfold=True)
        member = SimpleNamespace(role='left')
        with patch("probes.v24.duck_probe.workflow.inspect") as inspect:
            for dirty in (True, False):
                session = SimpleNamespace(document=SimpleNamespace(Changed=dirty))
                with self.assertRaisesRegex(ValueError, "Сверните.*Левое"):
                    trial.measured(session, member, {})
            inspect.assert_not_called()

    def test_restore_refuses_unknown_source_or_destination_before_first_write(self):
        from probes.v24.duck_probe import NAMES, checksums, restore
        with TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            work, backup = run/'work', run/'backup'
            for folder in (work, backup):
                folder.mkdir()
                for name in NAMES.values():
                    (folder/name).write_bytes(name.encode())
            original = checksums(run, backup)
            (work/NAMES['left']).write_bytes(b'edited')
            modified = checksums(run, work)
            for folder in (work, backup):
                last = folder/NAMES['root']
                last.write_bytes(b'unknown')
                before = checksums(run, work)
                with self.assertRaises(ValueError):
                    restore(run, work, backup, original, modified)
                self.assertEqual(checksums(run, work), before)
                last.write_bytes(last.name.encode())
            restore(run, work, backup, original, modified)
            self.assertEqual(checksums(run, work), original)
            self.assertEqual(checksums(run, backup), original)

    def setUp(self):
        roles = ('left', 'middle', 'right')
        sums = {role: str(i)*64 for i, role in enumerate((*roles, 'root'))}
        self.good = dict(external=True, same_ids=True, placements=True, assembly_record=True,
                         flat_isolated=True, unlocked=True, restore_verified=True, clean_exit=True,
                         moved=True, version=[24, 0, 7, 0], ids={r: r+'-id' for r in roles},
                         instances={r: str(uuid4()) for r in roles},
                         flat={r: 'guarded' for r in roles}, original=sums, restored=sums.copy(),
                         modified=dict(sums, middle='a'*64), max_error_mm=0.)

    def test_false_success(self):
        verify_d01(self.good)
        for key in ('external','same_ids','placements','assembly_record',
                    'flat_isolated','unlocked','restore_verified','clean_exit','moved'):
            for value in (False, None, 1, 'yes'):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    verify_d01(dict(self.good, **{key:value}))

    def test_incomplete_evidence(self):
        for key in self.good:
            report = deepcopy(self.good)
            del report[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_d01(report)
        for key in ('instances', 'ids', 'flat', 'original', 'modified', 'restored'):
            report = deepcopy(self.good)
            del report[key]['left']
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_d01(report)

    def test_inconsistent_evidence(self):
        g = self.good
        for change in (dict(restored=g['modified']), dict(modified=g['original']),
                       dict(modified=dict(g['modified'], root='b'*64)),
                       dict(ids=dict(g['ids'], right=g['ids']['left'])),
                       dict(instances=dict(g['instances'], left=g['instances']['middle'])),
                       dict(flat=dict(g['flat'], middle='unknown')),
                       dict(max_error_mm=.0011), dict(max_error_mm=float('nan')), dict(version=[23])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_d01(dict(g, **change))

    def test_entry_point_rejects_unspecified_or_busy_session(self):
        from probes.v24 import duck_trial
        import io
        with patch.object(duck_trial, 'WindowsCom') as com, patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(duck_trial.main([]), 2)
            com.assert_not_called()
            app = com.return_value.attach.return_value
            app.GetSystemVersion.return_value = True, 24, 0, 7, 0
            app.Documents.Count = 1
            self.assertEqual(duck_trial.main(['D01']), 1)
            app.Documents.Add.assert_not_called()
            app.Documents.Open.assert_not_called()

    def test_session_guard(self):
        def session(version=24, count=0):
            return SimpleNamespace(GetSystemVersion=lambda: (True,version,0,7,0),
                                   Documents=SimpleNamespace(Count=count))
        check_session(session())
        for app in (session(23), session(count=1)):
            with self.assertRaises(ValueError):
                check_session(app)

    def test_no_escape_from_run(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)/('D222-'+uuid4().hex)
            run.mkdir()
            child = run/'set'/'Утка.a3d'
            self.assertEqual(guard_path(run, child), child.resolve())
            for path in (run, run/'..'/'other.m3d', Path(str(run)+'-copy')/'left.m3d'):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    guard_path(run, path)
            src = run/'source.m3d'
            src.write_bytes(b'test')
            # Creating a real hard link requires extra permissions in the Windows sandbox.
            linked = SimpleNamespace(st_mode=src.stat().st_mode, st_nlink=2)
            with patch.object(Path, 'stat', return_value=linked), self.assertRaisesRegex(ValueError, 'ссылки'):
                guard_path(run, src)
