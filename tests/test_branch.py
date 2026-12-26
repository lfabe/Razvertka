"""Independent section and assembly checks for both fits of the branch tee."""
from math import cos,dist,hypot,pi,sin,sumprod
from types import SimpleNamespace
from unittest import TestCase

from razvertka.composite.model import KitError
from razvertka.elements.tee_03.adapter import Tee3
from razvertka.elements.tee_03.legs import Run,Tap
from .branch_cases import inset,seated


def readings(v):
    return {m.role:SimpleNamespace(**m.inputs,changes={},complete=True,unfolded=False)
            for m in Tee3().prepare(v).members}


class Branch(TestCase):
    def test_one_common_disagreement_leaves_other_fields_intact(self):
        from razvertka.composite.inspect import DimensionConflict
        for v in (seated(),inset()):
            m = readings(v)
            m['run'].C += 1.
            with self.assertRaises(DimensionConflict) as signal:
                Tee3().recover(m,v['basis'])
            self.assertEqual(signal.exception.actual.keys(),v.keys()-{'C'})
            for k,value in signal.exception.actual.items():
                if k!='basis':
                    self.assertAlmostEqual(value,v[k])

    def test_offset_sketch_forward_depth_stops_at_axis_in_v24(self):
        run,tap = Tee3().prepare(inset()).members
        p = Run().prepare(dict(run.inputs)).geometry
        self.assertEqual(p.depth(True),2.)
        self.assertGreater(p.depth(False),p.diameter)
        t = Tap().prepare(dict(tap.inputs)).geometry
        self.assertTrue(all(t.depth(side)>t.height for side in (False,True)))

    def test_seated_lip_must_fit_even_when_hole_is_shorter_than_pipe(self):
        # At 90° a 68.5 mm radius hole fits the last 70 mm of the run.
        # The 71.5 mm envelope of the branch still hangs over the rim.
        with self.assertRaisesRegex(KitError,'торца'):
            Tee3().prepare(dict(seated(),A=90.,L1=320.,B2=357.))

    def test_reference_dimensions_and_positions(self):
        for v,q,tx,axial,saddle,widths in (
                (inset(),63.5,383.205081,368.911645,153.753460,(942.907960,377.481283)),
                (seated(),68.305886,338.423234,363.048514,158.539697,(1008.135085,442.690595))):
            layout = Tee3().prepare(v)
            self.assertEqual(len(layout.joints),1)
            a,b = layout.members
            self.assertEqual((a.role,b.role),('run','tap'))
            self.assertEqual((a.key,b.key),('tee.03.run','tee.03.tap'))
            self.assertEqual(a.pose.point((0.,0.,v['L1'])),(v['L1'],0.,0.))
            self.assertLess(dist(b.pose.origin,(tx,v['C'],v['L3'])),1e-6)
            p,t = [e.prepare(dict(m.inputs)).geometry for m,e in zip(layout.members,(Run(),Tap()))]
            self.assertAlmostEqual(p.cutter,q,places=6)
            self.assertAlmostEqual(p.opening(0.,(v['D']-v['s'])/2)[2],axial,places=6)
            self.assertAlmostEqual(t.height_at(v['d']/2,0.),saddle,places=6)
            self.assertLess(dist((p.blank_length,t.blank_length),widths),1e-6)
            for m in layout.members:
                x,y = m.pose.x,m.pose.y
                self.assertAlmostEqual(sumprod(x,y),0.)
                self.assertEqual(m.pose.z,(x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]))

    def test_every_sample_is_on_both_cylinders_at_the_specified_offset(self):
        for v in (inset(),seated(),dict(inset(),A=90.,C=-38.)):
            a,b = Tee3().prepare(v).members
            p,t = [e.prepare(dict(m.inputs)).geometry for m,e in ((a,Run()),(b,Tap()))]
            for i in range(73):
                theta = i*pi/36
                for layer in (0.,v['s']):
                    r = v['D']/2-layer
                    x,y,z = a.pose.point(p.opening(theta,r))
                    self.assertAlmostEqual(hypot(y,z),r)
                    line = sumprod((x-v['L2'],y-v['C'],z),b.pose.x)
                    self.assertAlmostEqual(hypot(line,y-v['C']),p.cutter)
                    self.assertGreater(z,0.)
                    w = v['d']/2-layer
                    u,j = w*cos(theta),w*sin(theta)
                    x,y,z = b.pose.point((u,j,t.height_at(u,j)-v['L5']))
                    self.assertAlmostEqual(hypot(y,z),v['D']/2-(v['s'] if v['N']==1 else 0.))
                    self.assertGreater(z,0.)

    def test_basis_and_readback_do_not_average_or_overwrite(self):
        for v in (inset(),seated()):
            e = Tee3()
            displayed = dict(v,basis='inner',D=v['D']-2*v['s'],d=v['d']-2*v['s'])
            m = readings(displayed)
            self.assertEqual(e.editable_fields('run'),('B1',))
            self.assertEqual(e.editable_fields('tap'),('B2',))
            m['run'].H += 15.
            m['tap'].B = 224.
            actual = e.recover(m,'outer')
            for k,value in dict(v,L1=v['L1']+15.,B2=224.).items():
                self.assertAlmostEqual(actual[k],value) if k!='basis' else self.assertEqual(actual[k],value)
            m['run'].C += .01
            with self.assertRaises(KitError):
                e.recover(m,'outer')

    def test_reject_conflicting_fits_and_contacts(self):
        for v in (dict(seated(),L4=1.),dict(seated(),L5=-1.),dict(inset(),L4=.1),
                  dict(inset(),L5=250.),dict(inset(),L2=600.),dict(inset(),L3=110.),
                  dict(inset(),A=0.),dict(inset(),A=91.),dict(inset(),C=95.),dict(inset(),B1=90.),
                  dict(inset(),B1=125.),dict(inset(),B2=360.),dict(inset(),N=True),
                  dict(inset(),N=3),dict(inset(),s=0.),dict(inset(),d='')):
            with self.subTest(v=v),self.assertRaises(KitError):
                Tee3().prepare(v)
