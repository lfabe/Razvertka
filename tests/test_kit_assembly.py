"""Geometric and ownership gates for external assembly members."""
from dataclasses import replace
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from razvertka.composite.joints import classify, seam_steps
from razvertka.composite.model import KitError, Pose
from razvertka.elements.transition_02.geometry import solve
from razvertka.kompas_v24.assembly import _Assembly, _identity, _plane, _pose_error, _separation
from razvertka.kompas_v24.kit_session import KitSession
from tests.duck_cases import nominal, records


class JointTests(unittest.TestCase):
    def test_subtractive_faces_are_not_sheet_walls_and_must_clear_both_ends(self):
        from razvertka.kompas_v24.assembly import _interior_cut
        api = NS(query=lambda obj, kind: obj)
        face = Mock(Owner=NS(ModelObjectType=77), IsPlanar=False)
        face.IsConnectedWith.return_value = False
        self.assertTrue(_interior_cut(api, face, .5))
        face.Owner.ModelObjectType = 545
        self.assertFalse(_interior_cut(api, face, .5))
        face.Owner.ModelObjectType = 26
        face.IsPlanar = True
        self.assertFalse(_interior_cut(api, face, -.94))
        self.assertTrue(_interior_cut(api, face, 0.))

    def test_lip_step(self):
        self.assertEqual(classify(2., False, 0.), 'STEP')
        self.assertEqual(classify(.001, False, -.001), 'OK')
        for args in [(0., True, 0.), (0., False, .0011), (2., False, -.0011),
                     (2., True, 0.), (math.nan, False, 0.), (0., None, 0.),
                     (0., False, math.inf), (-1., False, 0.)]:
            with self.subTest(args=args), self.assertRaises(KitError):
                classify(*args)

    def test_same_start_opposite_winding(self):
        layout = solve(dict(nominal(), B2=270.))
        # Both start on +Z. The projected windings oppose at the first joint only.
        first, second = (seam_steps(layout, j) for j in layout.joints)
        self.assertTrue(first)
        # Just outside the 6 mm lip, the other side is still on its transition.
        t = math.atan(.35)
        c = 2/(2*(1-math.cos(t)))
        expected = c*math.cos(.06)+math.sqrt((102-c)**2-(c*math.sin(.06))**2)-100
        self.assertAlmostEqual(max(s.height for s in first), expected, places=5)
        self.assertFalse(second)

    def test_separated_seams_have_locations_on_both_joints(self):
        layout = solve(nominal())
        for joint in layout.joints:
            steps = seam_steps(layout, joint)
            self.assertEqual(len(steps), 2)
            self.assertEqual({s.role for s in steps}, {joint.first, joint.second})
            for s in steps:
                self.assertTrue(0 <= s.start < s.end <= 360)
                self.assertGreater(s.height, .001)
                self.assertLessEqual(s.height, 2.000001)

    def test_inner_boundary_reports_the_opposite_piece_of_material(self):
        layout = solve(nominal())
        j = layout.joints[0]
        outside = seam_steps(layout, j)
        inside = seam_steps(layout, j, inner=True)
        self.assertEqual([s.role for s in inside], ['middle', 'left'])
        self.assertAlmostEqual(inside[0].start, 90.)
        self.assertLess(outside[0].start, inside[0].start)
        self.assertAlmostEqual(inside[0].height, 2.)
        aligned = solve(dict(nominal(), B2=270.))
        self.assertFalse(seam_steps(aligned, aligned.joints[1], inner=True))


class SourceTests(unittest.TestCase):
    def test_closed_source_cannot_be_swapped_even_for_equal_ends(self):
        _, children = records()
        owner = KitSession(Mock(), read_envelope=lambda doc: doc.child)
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'left.m3d'
            path.write_bytes(b'left')
            owner._folder = path.parent
            h = NS(document=NS(Changed=False, child=children['left']), expected_path=path,
                   role='left', assert_current=Mock(), owner=owner)
            owner.confirm_source(h)
            self.assertEqual(owner.source('left', path), children['left'])
            path.write_bytes(b'right')
            with self.assertRaises(KitError):
                owner.source('left', path)


class AssemblyTests(unittest.TestCase):
    def test_plane_separation_precedes_warning(self):
        self.assertLessEqual(_separation((0., 0.), (.0008, .0008)), .001)
        for a, b in [((0., .0002), (0., 0.)), ((0., 0.), (.002, .002)),
                     ((-.0008, -.0008), (.0008, .0008)), ((0., 0.), (math.nan, 0.))]:
            with self.assertRaises(KitError):
                _separation(a, b)

    def test_pose_error_checks_the_ends_of_axes(self):
        original = solve(nominal()).members[0].pose
        tiny = 2e-6
        moved = replace(original, x=(0., -math.cos(tiny), math.sin(tiny)),
                        y=(0., math.sin(tiny), math.cos(tiny)))
        self.assertGreater(_pose_error(original, moved, 850.), .001)

    def test_wrong_role_or_parent_is_not_a_match(self):
        root, kids = records()
        link = root.links[0]
        _identity(root, link, kids['left'], 'Утка.a3d')
        for child in (kids['right'], replace(kids['right'], role='left'),
                      replace(kids['left'], parent=kids['right'].record.instance)):
            with self.assertRaises(KitError):
                _identity(root, link, child, 'Утка.a3d')

    def test_cap_tilt_over_the_whole_disk_and_wrong_sided_normal_are_rejected(self):
        unit = Pose((0.,)*3, (1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
        end = (0, unit.origin, unit.z, 1)
        for normal in [(0.,0.,-1.), (5e-7,0.,1.)]:
            face = NS(GetPoint=lambda *args: (True, *unit.origin), GetNormal=lambda *args: (True,*normal))
            with self.assertRaises(KitError):
                _plane(face, unit, end, 3000., 'left')

    def test_fixed_occurrence_is_released_for_update_and_refixed_on_failure(self):
        view = object.__new__(_Assembly)
        view.h = Mock(assert_current=Mock())
        view.api = Mock()
        view.api.pc.VT_ARRAY, view.api.pc.VT_R8 = 8192, 5
        part = Mock(Fixed=True)
        def update(redraw):
            self.assertFalse(part.Fixed)
            raise RuntimeError('update failed')
        part.UpdatePlacement.side_effect = update
        with self.assertRaisesRegex(RuntimeError, 'update failed'):
            view.move(part, solve(nominal()).members[0].pose, 'left')
        self.assertTrue(part.Fixed)

    def test_missing_occurrence_is_never_reinserted(self):
        view = object.__new__(_Assembly)
        view.h = Mock(assert_current=Mock())
        view.ids = Mock()
        view.top = Mock()
        view.ids.FindObjectById.side_effect = RuntimeError('missing id')
        link = records()[0].links[0]
        with self.assertRaises(KitError):
            view.find(link, Path(link.file))
        view.top.Parts.AddFromFile.assert_not_called()


class ProbeTests(unittest.TestCase):
    def test_explicit_d02_command(self):
        from probes.v24 import duck_trial
        with patch('probes.v24.duck_d02.run_d02', return_value=0) as run:
            self.assertEqual(duck_trial.main(['D02']), 0)
        run.assert_called_once_with()
