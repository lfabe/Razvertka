import math
from unittest import TestCase

from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.model import KitError
from razvertka.elements.elbow_02.adapter import RectElbow
from tests.section_elbow_cases import nominal, measured, change


class RectangularElbow(TestCase):
    def setUp(self):
        self.e = RectElbow()

    def test_example_legs_and_positions(self):
        layout = self.e.prepare(nominal())
        self.assertEqual(layout.key,'elbow.02')
        self.assertEqual([m.role for m in layout.members],['inlet','sector01','sector02','outlet'])
        self.assertEqual(len(layout.joints),3)
        heights = (207.179676972449,214.359353944898,214.359353944898,257.179676972449)
        for i,member in enumerate(layout.members):
            self.assertEqual(member.key,'shaped.rect')
            p = self.e.pipe.prepare(dict(member.inputs)).geometry
            self.assertAlmostEqual(p.H,heights[i])
            self.assertEqual(p.C1,15. if i<3 else 0.)
            self.assertEqual(p.C2,15. if i>0 else 0.)
            self.assertAlmostEqual(p.blank_length,702.983678852549)
            self.assertEqual(member.pose.y,(0.,0.,1.))
            axis = member.pose.point((0.,0.,p.limits(0.)[i>0]))
            if not i:
                self.assertLess(math.dist(axis,(300.,-100.,0.)),1e-8)
            if i==3:
                self.assertLess(math.dist(axis,(-150.,300.,0.)),1e-8)

    def test_contours_in_both_layers_meet_at_each_mitre(self):
        for count,angle in ((1,180.),(2,90.),(3,22.),(8,45.),(99,15.)):
            layout = self.e.prepare(nominal(count,basis='inner',A=196.,B=156.,C=angle,L1=0.,L2=0.))
            for first,second,joint in zip(layout.members,layout.members[1:],layout.joints):
                p,q = [self.e.pipe.prepare(dict(item.inputs)).geometry for item in (first,second)]
                for seg in p.profile():
                    for d in (0.,2.):
                        x,y = seg.point(.5,d)
                        a,b = first.pose.point((x,y,p.limits(x)[1])),second.pose.point((x,y,q.limits(x)[0]))
                        self.assertLess(math.dist(a,b),1e-8)
                        error = math.sumprod([u-v for u,v in zip(a,joint.center)],joint.normal)
                        self.assertLess(abs(error),1e-8)

    def test_permitted_dimensions_and_lip_clearance(self):
        for v in (dict(m=0),dict(m=1.5),dict(m=100),dict(C=0.),dict(C=181.),dict(R=102.),
                  dict(R=102.0005),dict(A=0.),dict(B=20.),dict(L1=-1.),dict(L=0.),dict(P2=64.),
                  dict(P2=-64.),dict(P3=True),dict(basis='in'),dict(P5=0.),dict(C=float('nan'))):
            with self.subTest(v=v),self.assertRaises(KitError):
                self.e.prepare(dict(nominal(),**v))
        v=nominal()
        del v['P2']
        with self.assertRaises(KitError):
            self.e.prepare(v)

    def test_recover_old_sizes_and_independent_shifts(self):
        for values in (nominal(1,C=180.,P1=-20.,P2=10.,P3=6.,L1=0.),
                       nominal(3,C=60.,basis='inner',A=196.,B=156.,L2=0.,R=315.,P5=-20.)):
            layout = self.e.prepare(values)
            data = measured(layout)
            recovered = self.e.recover(data,values['basis'])
            self.assertEqual(recovered.keys(),values.keys())
            for k,v in values.items():
                if k=='basis':
                    self.assertEqual(recovered[k],v)
                else:
                    self.assertAlmostEqual(recovered[k],v)
            update = self.e.plan_change(values,change(data,'inlet',shift=4.))
            for i,(old,new) in enumerate(zip(layout.members,update.members)):
                self.assertEqual(old.pose.point((0.,0.,-4. if i==0 else 0.)),new.pose.origin)
            self.assertEqual(self.e.editable_fields('outlet',values),(f"P{values['m']+2}",))
            self.assertTrue(self.e.requires_sync('inlet',change(data,'outlet',changes={'P':(1.,2.)})))
            self.assertFalse(self.e.requires_sync('inlet',change(data,'inlet',changes={'P':(1.,2.)})))
            self.assertTrue(self.e.moved(layout.members[0].pose, update.members[0].pose,layout))

    def test_recover_conflicts_and_changes(self):
        layout = self.e.prepare(nominal())
        data = measured(layout)
        updated = self.e.recover(change(data,'inlet',H=data['inlet'].H+15.),'inner')
        self.assertAlmostEqual(updated['L1'],115.)
        self.assertAlmostEqual(updated['A'],196.)
        self.assertAlmostEqual(updated['B'],156.)
        for role,k,v,key in [('inlet','A',202.,'A'),('sector02','B',162.,'B'),('inlet','Rv',7.,'Rv'),
                              ('outlet','C1',1.,'C'),('sector01','C1',15.1,'C'),
                              ('inlet','H',80.,'L1'),('sector02','H',215.,'R')]:
            with self.subTest(k=k),self.assertRaises(DimensionConflict) as err:
                self.e.recover(change(data,role,**{k:v}),'outer')
            self.assertIn(key,err.exception.conflicts)
        for altered in (change(data,'outlet',unfolded=True),change(data,'sector01',P=None),
                        change(data,'sector02',errors={'H':'error'}),change(data,'inlet',shift=float('nan'))):
            with self.assertRaises(KitError):
                self.e.recover(altered,'outer')
        with self.assertRaises(KitError):
            self.e.plan_change(nominal(1),data)

    def test_unmeasurably_small_angle(self):
        data = measured(self.e.prepare(nominal()))
        for role,m in data.items():
            data = change(data,role,C1=5e-324 if m.C1 else 0.,C2=5e-324 if m.C2 else 0.)
        with self.assertRaises(KitError):
            self.e.recover(data,'outer')
        with self.assertRaises(KitError):
            self.e.prepare(nominal(C=5e-324))

    def test_radial_clearance_is_strict_before_and_after_readback(self):
        for basis,A in (('outer',200.),('inner',196.)):
            values = nominal(1,basis=basis,A=A,C=180.,R=102.001)
            with self.subTest(basis=basis),self.assertRaises(KitError):
                self.e.prepare(values)
            valid = self.e.prepare(dict(values,R=102.00101))
            data = measured(valid)
            self.assertAlmostEqual(self.e.recover(data,basis)['R'],102.00101)
            # An external edit to the same equality must be a conflict.
            with self.assertRaises(DimensionConflict):
                self.e.recover(change(data,'sector01',H=404.002),basis)

    def test_shallow_turn_roundtrips_both_sketch_planes_without_false_movement(self):
        from dataclasses import replace
        from razvertka.elements.shaped_rect.reader import read_section
        values = nominal(10,C=1.,R=5000.,L1=5000.)
        initial = self.e.prepare(values)
        data = measured(initial)
        for item in initial.members:
            p = self.e.pipe.prepare(dict(item.inputs)).geometry
            def lines(top):
                v = p.contour(top)
                return list(zip(v,v[1:]+v[:1]))
            q = read_section(list(p.profile()),p.s,lines(False),lines(True),p.stock)
            data[item.role] = replace(data[item.role],**vars(q))
        actual = self.e.recover(data,'outer')
        proposed = self.e.plan_change(actual,data)
        self.assertLess(abs(actual['R']-values['R']),1e-8)
        for a,b in zip(initial.members,proposed.members):
            self.assertFalse(self.e.moved(a.pose,b.pose,proposed),a.role)
