"""ID 223 is a round lower opening, with X,Y moving the rectangular upper one."""
from dataclasses import replace
from math import cos,dist,radians,sin,sqrt
from unittest import TestCase

from razvertka.elements.transition_01.geometry import Layout
from razvertka.elements.transition_01.guides import guide_points,recover
from razvertka.elements.transition_round_rect.adapter import Transition2


class ReverseTransition(TestCase):
    def test_rectangle_dimensions_do_not_cross_the_outer_circle(self):
        from unittest.mock import Mock
        e = Transition2()
        page = e.form()
        canvas = Mock()
        canvas.winfo_width.return_value,canvas.winfo_height.return_value = (372,380)
        page.draw(canvas,page.profile(),False)
        x0,y0,x1,_ = canvas.create_oval.call_args_list[0].args
        text = {c.kwargs['text']:c.args for c in canvas.create_text.call_args_list}
        self.assertLess(text['A'][1],y0-8)
        self.assertLess(text['B'][0],x0-8)
        self.assertGreater(text['R'][0],x1+8)

    def test_moving_rectangle_and_independent_generator(self):
        e = Transition2()
        first = e.form().inputs
        self.assertEqual(first,dict(basis='outer',A=240.,B=200.,D=380.,H=350.,X=0.,Y=0.,
                                    R=60.,F=48.,s=2.,L=6.))
        a = e.prepare(first).geometry
        self.assertEqual(a.round_index,0)
        self.assertAlmostEqual(dist(*[(*wire[0].start,z) for wire,z in zip(a.profiles,(0.,350.))]),
                               355.57398155072724)
        second = dict(first,A=260.,B=210.,D=400.,R=68.,X=-20.,Y=15.,H=420.,F=138.,s=1.5,L=7.)
        t = e.prepare(second).geometry
        self.assertEqual(t.corner,(-82.,52.))
        self.assertEqual(t.circle,(0.,0.))
        self.assertEqual(t.rect,(-20.,15.))
        f = radians(138.)
        self.assertAlmostEqual(t.cone.generator(t.cone.b),sqrt(
            420**2+(-82-132*cos(f))**2+(52-132*sin(f))**2))
        for z in (0.,37.,192.,420.):
            x = -82.*z/420.
            y = 52.*z/420.
            r = 200.-132.*z/420.
            for step in (0.,.1,.5,1.):
                u = f+step*7./r
                self.assertLess(dist(t.contact(z,step),(x+r*cos(u),y+r*sin(u),z)),1.e-8)
        actual = recover(e.layout,t.profiles,guide_points(t),1.5)
        self.assertFalse(e.differences(second,vars(actual.inputs),'outer'))
        with self.assertRaises(ValueError):
            recover(Layout,t.profiles,guide_points(t),1.5)

    def test_end_order_changes_while_absolute_sizes_remain_equal(self):
        for f in (48.,138.,228.,318.):
            p = replace(Transition2.defaults,F=f)
            upper = Layout(p)
            lower = Transition2.layout(p)
            # The start, last seam and flats correspond. Arc boundaries have
            # separate relief angles on the two native v24 guide types.
            for w1,w2 in zip(upper.profiles,lower.profiles[::-1]):
                self.assertEqual(w1[0].start,w2[0].start)
                self.assertEqual(w1[-4:],w2[-4:])
                self.assertEqual([p.arc for p in w1],[p.arc for p in w2])
            for x,y in zip(upper.normal,(*lower.normal[:2],-lower.normal[2])):
                self.assertAlmostEqual(x,y)
            self.assertAlmostEqual(lower.anchor[2]+upper.anchor[2],p.H)
            for idx,profiles in ((0,lower.profiles),(1,upper.profiles)):
                self.assertAlmostEqual(max(seg.length() for seg in profiles[idx] if not seg.arc),.11)
                self.assertAlmostEqual(max(seg.length() for seg in profiles[1-idx] if not seg.arc),120.)

    def test_v24_preserves_the_eight_tangent_blends_and_diameter_tolerance(self):
        for model,angle in ((Layout,.012),(Transition2.layout,.0175)):
            t = model(Transition2.defaults)
            circle = t.profiles[model.round_index]
            blends = [p for p in circle if p.arc and abs(p.sweep-angle)<1.e-9]
            self.assertEqual(len(blends),8)
            for seg in blends:
                for point in (seg.start,seg.end):
                    self.assertLessEqual(abs(2*dist(point,t.circle)-t.inputs.D),.001)
            result = recover(model,t.profiles,guide_points(t),t.inputs.s)
            self.assertAlmostEqual(result.inputs.D,t.inputs.D,places=9)

    def test_upper_and_lower_contours_with_same_width_are_still_distinct(self):
        e = Transition2()
        values = dict(e.form().inputs,A=380.,B=380.)
        t = e.prepare(values).geometry
        self.assertEqual(t.inputs.A,t.inputs.D)
        with self.assertRaises(ValueError):
            recover(Layout,t.profiles,guide_points(t),2.)
        for wrong in (dict(R=0.),dict(R=190.),dict(F=270.),dict(F=29.),dict(L=0.)):
            with self.assertRaises(ValueError):
                e.prepare(dict(values,**wrong))
