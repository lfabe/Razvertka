"""One set of seam controls, two different projections."""
from unittest import TestCase
from unittest.mock import Mock

from razvertka.composite.inspect import Conflict
from razvertka.elements.tee_01.adapter import Tee1
from razvertka.elements.tee_02.adapter import Tee2
from .tee_cases import tee2,changed2
from .test_spatial_tee import readings
from .test_tee_form import before


class SpatialPage(TestCase):
    def test_inner_diameter_arrow_uses_inner_edges(self):
        page = Tee2().form()
        def width(v):
            canvas = Mock()
            page.draw(canvas,410,375,page.evaluate(v)[2])
            arrows = [c.args for c in canvas.create_line.call_args_list if c.kwargs.get('arrow')=='both']
            x,_,y,_ = arrows[0]
            return y-x
        self.assertAlmostEqual(width(dict(tee2(),basis='inner',D=196.))/width(tee2()),.98)

    def test_no_angle_field_in_the_spatial_view(self):
        page = Tee2().form()
        self.assertEqual(page.inputs,tee2())
        self.assertNotIn('A',page.labels)
        answer,hint,layout = page.evaluate(changed2())
        self.assertEqual(answer,changed2())
        self.assertIn('45°',hint)
        self.assertIn('90°',hint)
        canvas = Mock()
        page.draw(canvas,410,375,layout)
        labels = {c.kwargs['text'] for c in canvas.create_text.call_args_list}
        self.assertTrue({'B1   35°','B2   155°','B3   275°','L1','L2','L3','D'} <= labels)
        self.assertGreaterEqual(canvas.create_polygon.call_count,6)
        with self.assertRaises(ValueError):
            page.evaluate(dict(tee2(),L1='100'))
        answer,_,_ = page.evaluate(dict(tee2(),basis='inner',D='196',B1='128,75'))
        self.assertEqual(answer,dict(tee2(),basis='inner',D=196.,B1=128.75))

    def test_zone_of_control_is_one_seam_in_a_leg(self):
        for i in (1,2,3):
            b = before(f'leg{i}')
            b.actual = tee2()
            b.measurements = readings()
            b.root = Tee2().plan_change(b.actual,b.measurements)
            b.placements = {m.role:m for m in b.root.members}
            page = Tee2().form(b)
            self.assertIn('только угол',page.notice)
            key = f'B{i}'
            self.assertEqual(page.editable,(key,))
            answer,hint,_ = page.evaluate(dict(page.inputs,**{key:133.}))
            self.assertEqual(answer,{key:133.})
            self.assertNotIn('Переместятся',hint)

    def test_distinct_cut_conflicts_stay_distinct_in_the_shared_notice(self):
        b = before()
        b.conflicts['A'] = Conflict('Проверьте срезы.',{'leg2.C2':45.0004,'leg3.C1':45.})
        del b.actual['A']
        page = Tee1().form(b)
        self.assertIn('№2 C2 45,0004',page.notice)
        self.assertIn('№3 C1 45',page.notice)
