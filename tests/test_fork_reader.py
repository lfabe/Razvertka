"""Opposite sides of the mitre and the allowed seam-only transformation."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from razvertka.catalog import application_catalog
from razvertka.composite.inspect import KitSnapshot,validate_change
from razvertka.composite.model import KitError
from razvertka.composite.records import element_for
from razvertka.elements.tee_04.adapter import Tee4,Leg
from razvertka.elements.tee_04.reader import read_planes
from .fork_cases import symmetric,turned
from .test_fork import dimensions,section


def sketch(points):
    return list(zip(points,points[1:]+points[:1]))


def capture(v):
    e = Tee4()
    t = e.prepare(v)
    placements = {m.role:m for m in t.members}
    measured = {m.role:dimensions(m) for m in t.members}
    return KitSnapshot(t,{},measured,placements,{},'left',t.inputs,{},{},{},Path('copy'),e)


class ForkReadback(TestCase):
    def test_sheet_deviation_is_labelled_by_role(self):
        from razvertka.kompas_v24.kit_storage import _member_notice
        from razvertka.elements.tee_03.legs import Run
        notices = {}
        _member_notice(notices,'left',Leg(),'0,0400 мм')
        _member_notice(notices,'right',Leg(),'0,0142 мм')
        _member_notice(notices,'run',Run(),'0,0001 мм')
        self.assertEqual(notices['left'],'Левое звено. 0,0400 мм')
        self.assertEqual(notices['right'],'Правое звено. 0,0142 мм')
        self.assertEqual(notices['run'],Run.title+'. 0,0001 мм')

    def test_hidden_leg_and_persisted_contract(self):
        e = element_for('tee.04',1)
        self.assertIsInstance(e,Tee4)
        cat = application_catalog()
        self.assertIsInstance(cat.get(Leg.key),Leg)
        with self.assertRaises(ValueError):
            cat.for_command(Leg.key)
        self.assertIn('lowerCut',cat.get(Leg.key).role_types)

    def test_both_bevels_measured_without_the_saved_dimensions(self):
        for v in (symmetric(),turned()):
            m = Tee4().prepare(v).members[-1]
            piece = section(m)
            for dx in (0.,-20.,13.):
                p = replace(piece,offset=dx,shift=2.5)
                shell = SimpleNamespace(radius=p.diameter/2,slope=p.k,thickness=p.thickness,
                                        radius_at=p.radius,height=p.stock)
                lower = sketch(p.contour(False))
                upper = sketch(p.contour())
                values = read_planes([(b,a) for a,b in reversed(lower)],upper,shell,p.seam)
                for key in ('D','d','C1','C2','B','H'):
                    self.assertAlmostEqual(values[key],m.inputs[key])
                self.assertAlmostEqual(values['X'],dx)
                with self.assertRaises(ValueError):
                    read_planes(lower[:-1],upper,shell,p.seam)
                with self.assertRaises(ValueError):
                    read_planes(lower,sketch(p.contour()[:3]),shell,p.seam)
                a,_ = upper[1]
                high = p.contour()
                high[1] = (a[0],a[1],a[2]+1.)
                with self.assertRaises(ValueError):
                    read_planes(lower,sketch(high),shell,p.seam)

    def test_both_real_stock_allowances_checked_before_edit(self):
        before = replace(capture(symmetric()),origin='root')
        request = dict(symmetric(),L=62.3)
        self.assertEqual(validate_change(before,request).inputs['L'],62.3)
        m = before.measurements['right']
        m.stock += 4.
        with self.assertRaises(KitError) as ctx:
            validate_change(before,request)
        self.assertEqual(ctx.exception.code,'INVALID_INPUT')
        self.assertEqual(ctx.exception.role,'right')
        self.assertEqual(validate_change(before,dict(request,L=6.)).inputs['L'],6.)
        for key,bad in (('stock',None),('stock',float('nan')),('shift',float('inf'))):
            previous = getattr(m,key)
            setattr(m,key,bad)
            with self.subTest(key=key),self.assertRaises(KitError):
                validate_change(before,symmetric())
            setattr(m,key,previous)

    def test_manually_lowered_right_cut_changes_seam_limit(self):
        before = replace(capture(symmetric()),origin='root')
        request = dict(symmetric(),B1=205.,B2=265.67)
        self.assertEqual(validate_change(before,request).inputs['B2'],265.67)
        m = before.measurements['right']
        m.d += 4.*(m.D-m.d)/m.H
        m.H -= 4.
        with self.assertRaisesRegex(KitError,'265.65'):
            validate_change(before,request)
        self.assertEqual(validate_change(before,dict(request,B2=245.)).inputs['B2'],245.)

    def test_active_leg_can_turn_in_its_own_frame_without_moving_neighbour(self):
        before = capture(symmetric())
        expected = Tee4().prepare(dict(symmetric(),B1=205.))
        left,right = validate_change(before,{'B1':205.}).members
        self.assertEqual(left.pose,expected.members[0].pose)
        self.assertNotEqual(left.pose,before.placements['left'].pose)
        self.assertEqual(left.pose.z,before.placements['left'].pose.z)
        self.assertEqual(left.pose.origin,before.placements['left'].pose.origin)
        self.assertEqual(right.pose,before.placements['right'].pose)
        with self.assertRaises(KitError):
            validate_change(before,{'B2':213.})
        with self.assertRaises(KitError):
            validate_change(before,dict(symmetric(),Ar=27.))
        for role in ('left','right'):
            old = before.placements[role]
            pose = replace(old.pose,origin=(2.,0.,0.))
            tampered = replace(before,placements={**before.placements,role:replace(old,pose=pose)})
            with self.assertRaises(KitError):
                validate_change(tampered,{'B1':205.})
