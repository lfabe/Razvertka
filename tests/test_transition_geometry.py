"""Independent checks for the two loft guides and the ID 221 seam."""
from dataclasses import replace
from math import cos, dist, hypot, radians, sin, sqrt
from unittest import TestCase

from razvertka.elements.transition_01.geometry import Transition, Layout


class TransitionGuideTests(TestCase):
    def test_small_height_message_does_not_confuse_corner_offset_with_X(self):
        with self.assertRaisesRegex(ValueError,'Увеличьте H'):
            Layout(Transition(H=150.,X=0.,Y=0.))
        Layout(Transition(H=150.,X=20.,Y=0.))

    def test_round_trip_between_rectangle_and_circle(self):
        p = Transition()
        t = Layout(p)
        bottom, top = t.profiles
        self.assertEqual((len(bottom),len(top)), (21,21))
        self.assertEqual(sum(piece.arc for piece in bottom),17)
        self.assertEqual(t.circle,(0.,0.))
        self.assertAlmostEqual(t.cone.offset,hypot(104,74))
        self.assertAlmostEqual(t.cone.generator(t.cone.b),
            sqrt(400**2+(104-54*cos(radians(48)))**2+(74-54*sin(radians(48)))**2))
        self.assertEqual([round(x.length(),5) for x in bottom if not x.arc],[208,148,208,148])
        self.assertEqual([round(x.length(),5) for x in top if not x.arc],[.11]*4)
        self.assertEqual(len(t.cut),49)
        for z,wire in ((0,bottom),(400,top)):
            for a,b in zip(wire,wire[1:]):
                self.assertLess(dist(a.end,b.start),1e-8)
                self.assertLess(dist(a.tangent(1.),b.tangent(0.)),1e-8)
                self.assertGreater(a.length(),.1)
            self.assertLess(dist(t.contact(400-z,0.),(*wire[0].start,z)),1e-8)
            self.assertLess(dist(wire[-5].center, (104.,74.) if not z else (0.,0.)),1e-8)
        for a,b in zip(bottom,top):
            for i in range(5):
                self.assertLess(dist(a.tangent(i/4),b.tangent(i/4)),1e-8)

    def test_tangent_relief_and_four_corners_with_signed_center_offset(self):
        for theta,sx,sy in [(48,1,1),(138,-1,1),(228,-1,-1),(318,1,-1)]:
            p = Transition(X=-21.7,Y=11.9,F=theta,H=540.)
            t = Layout(p)
            self.assertEqual(t.circle,(-21.7,11.9))
            self.assertLess(dist(t.corner,(sx*104.,sy*74.)),1e-8)
            r = t.profiles[1]
            for segment in r[:17]:
                for i in range(21):
                    self.assertLessEqual(2*abs(dist(segment.point(i/20),t.circle)-100),.000661)
            for z in (0.,17.,114.,296.,540.):
                a = z/p.H
                x,y = ((1-a)*u+a*v for u,v in zip(t.circle,t.corner))
                radius = (1-a)*100+a*46
                for step in (0.,.5,1.):
                    u = radians(p.F)+step*6/radius
                    point = (x+radius*cos(u),y+radius*sin(u),p.H-z)
                    self.assertLess(dist(point,t.contact(z,step)),1e-8)
                    self.assertLess(dist(t.inverse(point),t.cone.contact(z,step)),1e-8)
            self.assertAlmostEqual(hypot(*t.normal),1.)
            self.assertAlmostEqual(dist(t.anchor,t.contact(p.H/2,0.)),p.s/2)

    def test_reject_impossible_stock_and_unsupported_seam(self):
        for args in [dict(D=92.),dict(H=0.),dict(A=92.),dict(B=92.),dict(R=-2.),
                     dict(F=360.),dict(F=-10.),dict(F=10.),dict(F=88.),dict(L=0.),
                     dict(X=float('inf')),dict(Y=True),dict(F=float('nan')),dict(s=0.),
                     dict(R=5.),dict(L=20.),dict(A=92.05)]:
            with self.subTest(**args), self.assertRaises(ValueError):
                Layout(replace(Transition(),**args))
