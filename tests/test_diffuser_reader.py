"""Measured cuts, anchors and in-place changes of conical sectors."""
from dataclasses import replace
from math import dist
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from razvertka.composite.inspect import KitSnapshot,validate_change,DimensionConflict
from razvertka.composite.model import KitError
from razvertka.composite.records import element_for
from razvertka.elements.elbow_04.adapter import Diffuser
from .diffuser_cases import diffuser,resized
from .test_diffuser import geometry


def capture(v,origin='sector01'):
    e = Diffuser()
    layout = e.prepare(v)
    poses = {m.role:m for m in layout.members}
    measured = {m.role:SimpleNamespace(**m.inputs,stock=geometry(m).stock,shift=0.,
                                       unfolded=False,complete=True,changes={}) for m in layout.members}
    return KitSnapshot(layout,{},measured,poses,{},origin,layout.inputs,{},{},{},Path('copy'),e)


class DiffuserReadback(TestCase):
    def test_member_warning_identifies_which_cone_to_review(self):
        from razvertka.elements.cone_06.adapter import Cone6
        from razvertka.kompas_v24.kit_storage import _member_notice
        notices = {}
        for role in ('sector01','sector02'):
            _member_notice(notices,role,Cone6(),'Срез 0,03 мм.')
            self.assertEqual(notices[role],f'Сектор {role[-2:]}. Срез 0,03 мм.')

    def test_sectors_reproduce_both_bases(self):
        self.assertIsInstance(element_for('elbow.04',1),Diffuser)
        for outer in (diffuser(1),diffuser(2),diffuser(),resized(),diffuser(C=180.,R=320.)):
            inner = dict(outer,basis='inner',D=outer['D']-2*outer['s'],d=outer['d']-2*outer['s'])
            for original in (inner,outer):
                snap = capture(original)
                for target in (inner,outer):
                    actual = Diffuser().recover(snap.measurements,target['basis'])
                    self.assertEqual(set(target),set(actual))
                    self.assertEqual(target['basis'],actual['basis'])
                    self.assertIs(type(actual['m']),int)
                    for k in set(target)-{'basis'}:
                        self.assertLess(abs(actual[k]-target[k]),1e-7)

    def test_manual_cylinder_trim_and_independent_angular_overrides(self):
        snap = capture(diffuser())
        snap.measurements['outlet'].H -= 8.5
        snap.measurements['sector02'].B = 315.
        v = Diffuser().recover(snap.measurements,'outer')
        self.assertAlmostEqual(v['l1'],111.5)
        self.assertEqual(v['B3'],315.)
        snap.measurements['sector03'].L = 8.
        with self.assertRaises(DimensionConflict) as exc:
            Diffuser().recover(snap.measurements,'outer')
        self.assertIn('L',exc.exception.conflicts)

    def test_disagreeing_cut_and_sizes_are_not_silently_accepted(self):
        for role,k in (('outlet','A'),('inlet','D'),('sector01','d'),('sector01','E'),
                       ('sector02','F'),('sector03','H'),('sector02','s')):
            snap = capture(diffuser())
            m = snap.measurements[role]
            setattr(m,k,getattr(m,k)+.5)
            with self.subTest(role=role,k=k),self.assertRaises(KitError):
                Diffuser().recover(snap.measurements,'outer')

    def test_sheet_conflict_does_not_conceal_an_inconsistent_cut(self):
        for field in ('s','L'):
            snap = capture(diffuser())
            m = snap.measurements['sector03']
            setattr(m,field,getattr(m,field)+1.)
            with self.assertRaises(DimensionConflict):
                Diffuser().recover(snap.measurements,'inner')
            m.F += .3
            with self.assertRaises(KitError) as exc:
                Diffuser().recover(snap.measurements,'inner')
            self.assertEqual(exc.exception.code,'INCONSISTENT')

    def test_adjustments_check_all_sectors_before_writing(self):
        s = capture(diffuser(),'root')
        m = s.measurements['sector02']
        m.shift = 1.25
        m.stock += 1.25
        actual = validate_change(s,resized())
        normal = Diffuser().prepare(resized())
        a,b = actual.members[2],normal.members[2]
        self.assertAlmostEqual(dist(a.pose.origin,b.pose.origin),1.25)
        self.assertLess(dist(a.pose.point((0.,0.,m.shift)),b.pose.origin),1e-10)
        s.measurements['sector03'].stock += 1500.
        with self.assertRaises(KitError) as exc:
            validate_change(s,resized())
        self.assertEqual(exc.exception.role,'sector03')
        with self.assertRaises(KitError):
            validate_change(s,diffuser(2))

    def test_each_seam_is_independent_with_fixed_axes(self):
        for i,role in enumerate(('inlet','sector01','sector02','sector03','outlet')):
            s = capture(diffuser(),role)
            own = f'B{i+1}'
            self.assertEqual(Diffuser().editable_fields(role,s.root.inputs),(own,))
            changed = validate_change(s,{own:143.})
            for m in changed.members:
                old = s.placements[m.role]
                self.assertEqual(m.pose.origin,old.pose.origin)
                self.assertEqual(m.pose.z,old.pose.z)
                if m.role==role:
                    self.assertEqual(m.inputs['B'],143.)
                else:
                    self.assertEqual(m,old)
            with self.assertRaises(KitError):
                validate_change(s,dict(C=94.))
            p = s.placements[role]
            s.placements[role] = replace(p,pose=replace(p.pose,origin=(1.,2.,3.)))
            with self.assertRaises(KitError):
                validate_change(s,{own:142.})
