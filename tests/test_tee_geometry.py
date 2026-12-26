"""Independent coordinates, measured cuts and ownership for the three-leg tee."""
from dataclasses import replace
from math import cos,dist,radians,sin,sqrt,sumprod
from unittest import TestCase

from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.model import KitError
from razvertka.composite.records import element_for
from razvertka.elements.cylinder_04.adapter import RidgeCylinder
from razvertka.elements.cylinder_04.reader import Measurement
from razvertka.elements.tee_01.adapter import Tee1

from .tee_cases import tee1,changed


V,EDIT = tee1(),changed()


def readings(v=V):
    return {m.role:Measurement(**m.inputs,margin=4.+i,unfolded=False,changes={},errors={})
            for i,m in enumerate(Tee1().prepare(v).members)}


class TeeGeometry(TestCase):
    def test_three_unequal_length_ridges(self):
        layout = Tee1().prepare(V)
        self.assertIsInstance(element_for(layout.key,1),Tee1)
        self.assertEqual(tuple(m.role for m in layout.members),('leg1','leg2','leg3'))
        self.assertEqual([(m.inputs['C1'],m.inputs['C2']) for m in layout.members],
                         [(22.5,22.5),(22.5,45.),(45.,22.5)])
        for i,m in enumerate(layout.members):
            self.assertEqual(m.key,'cylinder.04')
            p = RidgeCylinder().prepare(dict(m.inputs)).geometry
            self.assertEqual(p.seam_angle,V[f'B{i+1}'])
            self.assertAlmostEqual(p.blank_length,628.7686950495524)
            self.assertAlmostEqual(p.low,(230.-100.*(sqrt(2)-1),160.,210.)[i])
            self.assertLess(dist(m.pose.point((0.,0.,5.)),(0.,0.,0.)),1e-9)
            self.assertEqual(m.pose.y,(0.,0.,1.))
            self.assertEqual(m.pose.x,(-m.pose.z[1],m.pose.z[0],0.))
        other = Tee1().prepare(dict(EDIT,D=217.,basis='inner'))
        for m,xy in zip(other.members,((0.,265.),(-253.937134,-177.808695),(274.415935,-192.148106))):
            p = RidgeCylinder().prepare(dict(m.inputs)).geometry
            self.assertAlmostEqual(p.blank_length,693.9907343111771)
            self.assertLess(dist(m.pose.point((0.,0.,p.stock)),(*xy,0.)),.000001)

    def test_cuts_meet_their_own_half_plane_on_both_layers(self):
        for angle in (62.,90.,110.,120.,170.,180.):
            t = Tee1().prepare(dict(V,A=angle))
            members = {m.role:m for m in t.members}
            self.assertEqual(len(t.joints),3)
            for j in t.joints:
                first,second = (members[r] for r in (j.first,j.second))
                n = j.normal
                self.assertAlmostEqual(sumprod(n,n),1.)
                self.assertLess(sumprod(n,first.pose.z),0.)
                self.assertGreater(sumprod(n,second.pose.z),0.)
                for r in (98.,100.,102.):
                    for phi in (-90.,-65.,0.,30.,90.):
                        x,y = r*cos(radians(phi)),r*sin(radians(phi))
                        points = []
                        for role,a in ((first,x),(second,-x)):
                            p = RidgeCylinder().prepare(dict(role.inputs)).geometry
                            point = role.pose.point((a,y,p.stock-p.height_at(a)))
                            points.append(point)
                            self.assertAlmostEqual(sumprod(point,n),0.)
                            self.assertLessEqual(sumprod(point,(-n[1],n[0],0.)),1e-9)
                        self.assertLess(dist(*points),1e-9)

    def test_reject_before_creating_files(self):
        for changes in (dict(A=0.),dict(A=-15.),dict(A=180.01),dict(A=1.),dict(A=True),
                        dict(A=float('nan')),dict(L1=0.),dict(L2=99.),dict(L3=100.),
                        dict(s=0.),dict(D=-1.),dict(L=80.),dict(B1=360.),dict(extra=1.)):
            with self.subTest(changes=changes),self.assertRaises(KitError) as ctx:
                Tee1().prepare(dict(V,**changes))
            self.assertEqual(ctx.exception.code,'INVALID_INPUT')

    def test_actual_length_seams_margins_and_basis(self):
        e = Tee1()
        measured = readings()
        measured['leg2'] = replace(measured['leg2'],basis='inner',D=196.,H=293.,B=53.)
        actual = e.recover(measured,'outer')
        self.assertEqual(actual,dict(V,L2=293.,B2=53.))
        self.assertEqual(e.recover(measured,'inner'),dict(actual,D=196.,basis='inner'))
        t = e.plan_change(actual,measured)
        for i,m in enumerate(t.members):
            self.assertEqual(e.editable_fields(m.role),(f'B{i+1}',))
            self.assertLess(dist(m.pose.point((0.,0.,4.+i)),(0.,0.,0.)),1e-8)
        self.assertEqual(set(e.editable_fields('root')),set(V))
        with self.assertRaises(KitError):
            e.editable_fields('left')
        self.assertEqual(e.recover(readings(dict(V,A=180.)),'outer'),dict(V,A=180.))

    def test_one_wrong_cut_never_becomes_a_mean_angle(self):
        for k in ('leg1','leg2','leg3'):
            for field in ('C1','C2'):
                measured = readings()
                m = measured[k]
                measured[k] = replace(m,**{field:getattr(m,field)+.003})
                with self.assertRaises(DimensionConflict) as ctx:
                    Tee1().recover(measured,'outer')
                self.assertIn('A',ctx.exception.conflicts)
                self.assertNotIn('A',ctx.exception.actual)
                self.assertEqual(ctx.exception.actual['L2'],260.)
        measured = readings()
        measured['leg1'] = replace(measured['leg1'],D=201.,s=1.75,L=7.)
        with self.assertRaises(DimensionConflict) as ctx:
            Tee1().recover(measured,'outer')
        self.assertEqual(set(ctx.exception.conflicts),{'s','L','D'})

    def test_absent_unfolded_and_invalid_parts(self):
        for change in (dict(margin=None),dict(margin=float('nan')),dict(unfolded=True),
                       dict(margin=0.),dict(C1=None),dict(C2=float('inf'))):
            measured = readings()
            measured['leg3'] = replace(measured['leg3'],**change)
            with self.assertRaises(KitError):
                Tee1().recover(measured,'outer')
        with self.assertRaises(KitError):
            Tee1().recover({},'outer')

    def test_straight_run_recovered_from_actual_sketch_coordinates(self):
        from razvertka.elements.cylinder_04.reader import read_ridge
        for d in (200.,250.,260.,300.):
            for a in (180.,179.99):
                inputs = dict(V,A=a,D=d)
                measured = readings(inputs)
                for role,m in measured.items():
                    p = RidgeCylinder().prepare({
                        k:getattr(m,k) for k in ('basis',*RidgeCylinder.dimensions)}).geometry
                    pts = p.contour()
                    h,c1,c2,margin = read_ridge(list(zip(pts,pts[1:]+pts[:1])),p.stock,d/2+p.thickness)
                    measured[role] = replace(m,H=h,C1=c1,C2=c2,margin=margin)
                angle = Tee1().recover(measured,'outer')['A']
                if a == 180.:
                    self.assertEqual(angle,a)
                else:
                    self.assertAlmostEqual(angle,a)
