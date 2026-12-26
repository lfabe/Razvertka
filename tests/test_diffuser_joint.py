"""Verify the complete mating ellipse and the generated end profiles."""
from dataclasses import replace
from math import cos,dist,hypot,sin,sumprod,tau
from unittest import TestCase

from razvertka.composite.model import KitError
from razvertka.elements.elbow_04.geometry import solve
from razvertka.elements.elbow_04.joint import check_positions,ellipse,profiles,steps
from .diffuser_cases import diffuser,resized
from .test_diffuser import geometry


class ActualJoint(TestCase):
    def test_ellipses_include_the_taper_and_both_wall_offsets(self):
        for v in (diffuser(1),diffuser(2),diffuser(),resized(),diffuser(C=170.,R=390.)):
            layout = solve(v)
            actual = {m.role:m for m in layout.members}
            params = check_positions(layout,actual)
            estimates = steps(layout)
            self.assertEqual(len(estimates),len(layout.joints))
            for j,(bend,lip) in zip(layout.joints,estimates):
                self.assertGreaterEqual(bend,0.)
                self.assertGreater(lip,v['s'])
                first,second = [actual[r] for r in (j.first,j.second)]
                for layer in (-1,0,1):
                    a,b = [ellipse(m.pose,params[m.role],j,layer) for m in (first,second)]
                    for n in range(32):
                        t = n*tau/32
                        x,y = [o.point(t) for o in (a,b)]
                        if not layer:
                            self.assertLess(dist(x,y),1e-8)
                        self.assertLessEqual(dist(x,y),(bend if layer<0 else lip)+1e-8)
                        for m,pt in ((first,x),(second,y)):
                            p,pose = params[m.role],m.pose
                            d = tuple(val-base for val,base in zip(pt,pose.origin))
                            r = hypot(sumprod(d,pose.x),sumprod(d,pose.y))
                            expected = (p.radius(sumprod(d,pose.z))+layer*p.step
                                        if m.key=='cone.06' else p.diameter/2+layer*p.thickness)
                            self.assertAlmostEqual(r,expected)
                            self.assertAlmostEqual(sumprod(pt,j.normal),sumprod(j.center,j.normal))

    def test_analytical_caps_on_main_wall_two_rises_and_lip(self):
        layout = solve(diffuser(B2=12.,B3=278.,B4=329.))
        for index,m in enumerate(layout.members[1:-1]):
            p = geometry(m)
            for upper in (False,True):
                j = layout.joints[index+upper]
                points = list(profiles(p,upper))
                self.assertGreater(len(points),90)
                for x,y,z in points:
                    self.assertAlmostEqual(p.plane_at(upper,x*p.direction[0]+y*p.direction[1]),z)
                    self.assertAlmostEqual(sumprod(j.normal,m.pose.point((x,y,z))),
                                           sumprod(j.normal,j.center))
                    r = hypot(x,y)
                    self.assertLessEqual(abs(r-p.radius(z)),p.step+1e-8)

    def test_shift_allowed_but_false_positions_and_cut_changes_rejected(self):
        layout = solve(diffuser())
        first,m,*others = layout.members
        delta = m.pose.point((0.,0.,-1.5))
        m = replace(m,pose=replace(m.pose,origin=delta))
        layout = replace(layout,members=(first,m,*others))
        actual = {v.role:v for v in layout.members}
        p = check_positions(layout,actual)
        self.assertAlmostEqual(p[m.role].shift,1.5)
        for wrong in (replace(m,pose=replace(m.pose,origin=m.pose.point((1.e-4,0.,0.)))),
                      replace(m,inputs=dict(m.inputs,F=12.)),
                      replace(m,key='cylinder.02')):
            with self.assertRaises(KitError):
                check_positions(replace(layout,members=(first,wrong,*others)),
                                {**actual,m.role:wrong})
        with self.assertRaises(KitError):
            check_positions(layout,{**actual,m.role:others[0]})
