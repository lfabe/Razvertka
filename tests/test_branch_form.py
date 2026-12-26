"""Two fit choices share a page without leaking inactive clearance settings."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.tee_03.adapter import Tee3
from .branch_cases import inset,seated
from .test_branch import readings


class BranchFormTest(TestCase):
    def test_gap_remains_visible_when_outlet_moves(self):
        page = Tee3().form()
        page.poses = {m.role:m.pose for m in Tee3().prepare(inset()).members}
        hint = page.evaluate(dict(inset(),L3=315.))[1]
        self.assertIn('Зазор',hint)
        self.assertIn('Перемест',hint)
        self.assertIn('ответвление',hint)
        self.assertEqual(len(hint.splitlines()),2)

    def test_both_arrow_lengths_follow_the_selected_diameter_basis(self):
        from math import dist
        page = Tee3().form()
        def arrows(v):
            canvas = Mock()
            page.draw(canvas,380,425,page.evaluate(v)[2])
            return [dist(c.args[:2],c.args[2:4]) for c in canvas.create_line.call_args_list
                    if c.kwargs.get('arrow')=='both']
        d,D = arrows(inset())[:2]
        a,b = arrows(dict(inset(),basis='inner',D=296.,d=116.))[:2]
        self.assertAlmostEqual(a/d,116./120)
        self.assertAlmostEqual(b/D,296./300)

    def test_modes_and_independent_controls(self):
        page = Tee3().form()
        self.assertEqual(page.inputs,inset())
        self.assertIn('B2',page.labels)
        for expected in (inset(),seated()):
            values,hint,layout = page.evaluate(dict(expected,s=str(expected['s']).replace('.',',')))
            self.assertEqual(values,expected)
            self.assertIn('Отверстие',hint)
            canvas = Mock()
            page.draw(canvas,380,425,layout)
            labels = [cue.kwargs['text'] for cue in canvas.create_text.call_args_list]
            for key in ('D','d','L1','L2','L3','A','C'):
                self.assertIn(key,labels)
        with self.assertRaisesRegex(ValueError,'L4'):
            page.evaluate(dict(inset(),L4=.25))

    def test_leg_restricts_the_answer(self):
        e = Tee3()
        v = seated()
        layout = e.prepare(v)
        for role,key in (('run','B1'),('tap','B2')):
            old = SimpleNamespace(origin=role,root=layout,actual=v,measurements=readings(v),
                                  files={'root':Path('test.a3d')},changes={},conflicts={},
                                  placements={m.role:m for m in layout.members})
            page = e.form(old)
            self.assertEqual(page.editable,(key,))
            self.assertIn('только угол',page.notice)
            self.assertEqual(page.evaluate(dict(v,**{key:205.}))[0],{key:205.})
