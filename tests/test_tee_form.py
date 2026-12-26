from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from razvertka.composite.inspect import Conflict
from razvertka.elements.tee_01.adapter import Tee1
from .tee_cases import tee1,changed
from .test_tee_geometry import readings


def before(role='root'):
    layout = Tee1().prepare(tee1())
    return SimpleNamespace(origin=role,root=layout,actual=tee1(),measurements=readings(),
                           files={'root':Path('Тройник.a3d')},changes={},conflicts={},
                           placements={m.role:m for m in layout.members})


class TeePage(TestCase):
    def test_create_uses_checked_dimensions_and_three_separate_seam_views(self):
        page = Tee1().form()
        self.assertEqual(page.inputs,tee1())
        self.assertTrue(page.composite)
        self.assertFalse(page.native_flat)
        answer,hint,layout = page.evaluate(changed())
        self.assertEqual(answer,changed())
        self.assertIn('27,5',hint)
        self.assertIn('35',hint)
        canvas = Mock()
        page.draw(canvas,424,390,layout)
        self.assertEqual(canvas.create_polygon.call_count,3)
        labels = {c.kwargs['text'] for c in canvas.create_text.call_args_list}
        self.assertTrue({'B1   35°','B2   155°','B3   275°','L1','L2','L3','D'} <= labels)
        positions = {c.kwargs['text']:c.args for c in canvas.create_text.call_args_list}
        top = canvas.create_polygon.call_args_list[0].args
        self.assertGreater(positions['L1'][0],max(x for x,_ in top)+9)
        self.assertGreater(abs(positions['A'][0]-positions['D'][0]),8)
        for a in ('0','181',''):
            with self.assertRaises(ValueError):
                page.evaluate(dict(tee1(),A=a))
        answer,_,_ = page.evaluate(dict(tee1(),A='112,5'))
        self.assertEqual(answer['A'],112.5)

    def test_member_edits_just_one_seam_and_keeps_measured_stock(self):
        for i in (1,2,3):
            page = Tee1().form(before(f'leg{i}'))
            self.assertIn('только угол',page.notice)
            key = f'B{i}'
            self.assertEqual(page.editable,(key,))
            answer,_,t = page.evaluate(dict(page.inputs,**{key:53.}))
            self.assertEqual(answer,{key:53.})
            self.assertAlmostEqual(t.members[0].pose.origin[1],-4.)

    def test_manual_angle_conflict_requires_an_explicit_choice(self):
        b = before()
        b.conflicts['A'] = Conflict('Проверьте срезы.',{'leg2.C1':30.,'leg3.C2':25.})
        del b.actual['A']
        page = Tee1().form(b)
        self.assertIsNone(page.inputs['A'])
        self.assertIn('№2 C1',page.notice)
        self.assertIn('№3 C2',page.notice)
        with self.assertRaises(ValueError):
            page.evaluate(page.inputs)
        self.assertEqual(page.evaluate(dict(page.inputs,A=110.))[0]['A'],110.)
