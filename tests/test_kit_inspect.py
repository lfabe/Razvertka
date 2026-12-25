"""No COM. Read saved kits plus live measurements and test privileges before any write."""
from dataclasses import replace
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from razvertka.composite.create import create
from razvertka.composite.inspect import capture, validate_change, assert_fresh
from razvertka.composite.model import KitError
from razvertka.elements.transition_02.adapter import Duck
from razvertka.elements.transition_02.reader import recover
from tests.duck_cases import nominal
from tests.kit_fake import FakeBackend


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.parent = Path(self.temp.name).resolve()
        self.backend = FakeBackend()
        self.root = create(self.backend, Duck(), nominal(), self.parent, 'Утка')
        self.backend.saves.clear()
        self.backend.calls.clear()

    def snap(self):
        return capture(self.backend, Duck())

    def test_changed_left(self):
        self.backend.extend_left(10.)
        snap = capture(self.backend, Duck())
        self.assertAlmostEqual(snap.actual['L1'], 210.)
        self.assertAlmostEqual(snap.actual['L3'], 860.)
        self.assertAlmostEqual(snap.actual['H'], 300.)
        self.assertEqual(snap.root.inputs['L1'], 200.)
        self.assertEqual(set(snap.movements), {'left', 'middle', 'right'})
        self.assertFalse(snap.conflicts)
        self.assertFalse(snap.backup.exists())
        self.assertFalse(self.backend.saves)

    def test_mixed_diameter_basis_roundtrip(self):
        self.backend.change('right', basis='inner', D=196.)
        before = self.snap()
        self.assertEqual(before.actual['D'], 200.)
        inner = recover(dict(before.measurements), 'inner')
        self.assertEqual(inner['D'], 196.)
        a, b = (validate_change(before, v) for v in (dict(before.actual), inner))
        for left, right in zip(a.members, b.members):
            self.assertEqual(left.pose, right.pose)

    def test_middle_shift_is_not_a_user_dimension(self):
        self.backend.change('middle', shift=4.25)
        snap = self.snap()
        self.assertEqual(snap.movements, ('middle',))
        self.assertNotIn('shift', snap.actual)
        plan = validate_change(snap, dict(snap.actual))
        m = plan.members[1]
        self.assertLess(math.dist(m.pose.point((0., 0., 4.25)), self.root.links[1].pose.origin), 1e-8)
        self.assertAlmostEqual(snap.actual['L3'], 850.)

    def test_no_averaging_and_explicit_resolution(self):
        self.backend.change('left', D=210.)
        snap = self.snap()
        self.assertNotIn('D', snap.actual)
        self.assertEqual(snap.conflicts['D'].values['left'], 210.)
        self.assertEqual(snap.conflicts['D'].values['right'], 200.)
        with self.assertRaises(KitError):
            validate_change(snap, dict(snap.actual))
        resolved = validate_change(snap, dict(snap.actual, D=208.))
        self.assertTrue(all(m.inputs['D'] == 208. for m in resolved.members))
        self.backend.active_role = 'left'
        with self.assertRaises(KitError):
            validate_change(self.snap(), dict(nominal(), B1=20.))
        self.assertFalse(self.backend.saves)

    def test_common_geometry_conflicts(self):
        for field, v, missing in [('s', 2.1, 's'), ('L', 8., 'L'),
                                  ('A1', 17., 'H'), ('A2', 19., 'L3'), ('A3', 179., 'H')]:
            with self.subTest(field=field):
                old = self.backend.measured['middle']
                self.backend.change('middle', **{field: v})
                snap = self.snap()
                self.assertTrue(snap.conflicts)
                self.assertNotIn(missing, snap.actual)
                self.assertIn('B2', snap.actual)
                with self.assertRaises(KitError):
                    validate_change(snap, dict(snap.actual))
                validate_change(snap, nominal())
                self.backend.measured['middle'] = old

    def test_incomplete_unsaved_or_unfolded(self):
        for change in (dict(A1=None), dict(shift=math.nan), dict(B=True), dict(unfolded=True),
                       dict(errors={'B': 'повреждено'})):
            old = self.backend.measured['middle']
            self.backend.change('middle', **change)
            with self.assertRaises(KitError):
                self.snap()
            self.backend.measured['middle'] = old
        self.backend.dirty.add('right')
        with self.assertRaises(KitError):
            self.snap()
        self.assertFalse(self.backend.saves)

    def test_forged_member_edit(self):
        self.backend.active_role = 'left'
        snap = self.snap()
        self.assertEqual(snap.origin, 'left')
        self.assertEqual(self.backend.active_role, 'left')
        for changes in (dict(D=201.), dict(B2=89.), dict(L1=201.), dict(basis='inner', D=196.),
                        dict(s=2.000001), dict(role='root')):
            with self.assertRaises(KitError):
                validate_change(snap, dict(snap.actual, **changes))
        self.assertFalse(self.backend.saves)
        self.assertEqual(list(self.parent.iterdir()), [self.parent/'Утка'])

    def test_own_angle_only_and_no_implicit_sync(self):
        for i, role in enumerate(('left', 'middle', 'right'), 1):
            self.backend.active_role = role
            snap = self.snap()
            field = f'B{i}'
            self.assertEqual(Duck().editable_fields(role), (field,))
            for request in ({field: '42,5'}, dict(snap.actual, **{field: 42.5})):
                result = validate_change(snap, request)
                self.assertEqual([m.inputs['B'] for m in result.members],
                                 [42.5 if m.role == role else 90. for m in result.members])
        self.backend.extend_left(10.)
        with self.assertRaises(KitError):
            validate_change(self.snap(), {'B3': 12.})

    def test_display_roundoff_never_edits_a_locked_dimension(self):
        self.backend.active_role = 'left'
        for role in ('left', 'middle', 'right'):
            self.backend.change(role, L=6.000000000000005)
        before = self.snap()
        layout = validate_change(before, dict(nominal(), B1=123.))
        self.assertEqual(layout.inputs['L'], before.actual['L'])
        self.assertEqual(layout.inputs['B1'], 123.)

    def test_manual_seam_and_moved_occurrence(self):
        self.backend.active_role = 'middle'
        self.backend.change('middle', B=15.)
        self.assertAlmostEqual(self.snap().actual['B2'], 15.)
        self.backend.active_role = 'right'
        with self.assertRaises(KitError):
            validate_change(self.snap(), {'B3': 18.})
        self.backend.change('middle', B=90.)
        self.backend.displace('left')
        snap = self.snap()
        self.assertEqual(snap.movements, ('left',))
        with self.assertRaises(KitError):
            validate_change(snap, {'B3': 18.})

    def test_no_silent_repair_of_neighbour_with_a_stale_child_record(self):
        self.backend.active_role = 'middle'
        self.backend.change('right', changes={'B': (85., 90.)})
        with self.assertRaises(KitError):
            validate_change(self.snap(), {'B2': 17.})

    def test_stale_neighbor(self):
        self.backend.active_role = 'middle'
        before = self.snap()
        self.backend.traces['right'] = ('sketch changed',)
        current = self.snap()
        self.assertEqual(before.actual, current.actual)
        with self.assertRaises(KitError):
            assert_fresh(before, current)

    def test_hash_placement_and_foreign_changes(self):
        before = self.snap()
        self.backend.paths['right'].write_bytes(b'outside change')
        with self.assertRaises(KitError):
            assert_fresh(before, self.snap())
        before = self.snap()
        self.backend.displace('middle')
        with self.assertRaises(KitError):
            assert_fresh(before, self.snap())
        before = self.snap()
        self.backend.foreign['left'] = (('hole', False, 32),)
        with self.assertRaises(KitError):
            assert_fresh(before, self.snap())

    def test_live_identity_and_stable_snapshot(self):
        before = self.snap()
        current = self.snap()
        self.assertNotEqual(before.backup, current.backup)
        assert_fresh(before, current)
        self.backend.identities['right'] += 1
        changed = self.snap()
        with self.assertRaises(KitError):
            assert_fresh(before, changed)
        self.assertEqual(before.serializable(), changed.serializable())
        raw = json.loads(json.dumps(before.serializable(), allow_nan=False))
        self.assertEqual(raw, before.serializable())
        self.assertEqual(raw['instance'], before.root.instance)
        self.assertNotIn(str(before.backup), str(raw))
        with self.assertRaises(TypeError):
            before.actual['D'] = 123.

    def test_wrong_origin_or_substituted_link(self):
        self.backend.active_role = 'left'
        self.backend.records['left'] = self.backend.records['right']
        with self.assertRaises(KitError):
            self.snap()
        self.assertNotIn('measure:middle', self.backend.calls)
        self.assertEqual(self.backend.active_role, 'left')


class SketchTests(unittest.TestCase):
    def test_root_only_counts_foreign_components_and_actual_mates(self):
        from types import SimpleNamespace as NS
        from razvertka.kompas_v24.kit_backend import _assembly_operations
        from tests.duck_cases import records
        root, _ = records()
        api = NS(query=lambda obj, kind: obj)
        origin = NS(Reference=1, ModelObjectType=4)
        mate = NS(Reference=22, ModelObjectType=144)
        group = NS(Reference=23, ModelObjectType=143, SubFeatures=lambda *args: [mate])
        parts = [NS(Reference=i+2, ModelObjectType=104, key=l.occurrence) for i, l in enumerate(root.links)]
        other = NS(Reference=10, ModelObjectType=104, key='foreign')
        top = NS(DefaultObject=lambda kind: origin,
                 SubFeatures=lambda *args: [origin, *parts, other, group])
        doc = NS(TopPart=top, GetObjectId=lambda obj, parent: obj.key)
        self.assertEqual(list(_assembly_operations(api, doc, root)), [other, mate])

    def test_trace_covers_the_closing_edges_of_the_cut(self):
        from types import SimpleNamespace as NS
        from razvertka.kompas_v24.kit_backend import _sketch_trace
        api = NS(query=lambda obj, kind: obj)
        points = [(0., 1., 0.), (0., 2., 0.)]
        line = NS(IsArc=False, GetPoint=lambda side: (True, *points[int(side)]))
        roles = {'slopeSketch': NS(ModelObjects=lambda kind: [line])}
        before = _sketch_trace(api, roles)
        points.reverse()
        self.assertEqual(before, _sketch_trace(api, roles))
        points[1] = (3., 1., 0.)
        self.assertNotEqual(before, _sketch_trace(api, roles))
