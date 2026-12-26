"""Fork controls, basis conversion and independent seam-only edits."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.tee_04.adapter import Tee4
from razvertka.elements.tee_04.form import change_basis
from .fork_cases import symmetric,turned
from .test_fork_reader import capture


class ForkFormTest(TestCase):
    def test_symmetric_drawing_and_projected_length(self):
        page = Tee4().form()
        self.assertEqual(page.inputs,symmetric())
        self.assertEqual(page.editable,('basis',*Tee4.fields))
        values,hint,layout = page.evaluate(dict(turned(),s='1,5'))
        self.assertEqual(values,turned())
        self.assertIn('70°',hint)
        self.assertIn('320,079',hint)
        canvas = Mock()
        page.draw(canvas,394,348,layout)
        texts = [r.kwargs['text'] for r in canvas.create_text.call_args_list]
        for key in ('D','d','Ar','Lp'):
            self.assertIn(key,texts)
        self.assertEqual(len([s for s in texts if s.startswith('B')]),2)
        with self.assertRaisesRegex(ValueError,'шов|Шов'):
            page.evaluate(dict(symmetric(),B2=20.))

    def test_basis_roundtrip_uses_the_normal_not_radial_thickness(self):
        v = symmetric()
        lower,upper = change_basis(v,'inner')
        self.assertAlmostEqual(lower,295.939108,places=5)
        self.assertAlmostEqual(upper,155.939108,places=5)
        self.assertEqual(change_basis(dict(v,D=lower,d=upper,basis='inner'),'outer'),(300.,160.))

    def test_left_seam_only(self):
        from dataclasses import replace
        snap = replace(capture(symmetric()),files={'root':Path('Сборка.a3d')})
        page = Tee4().form(snap)
        self.assertEqual(page.editable,('B1',))
        self.assertIn('только угол',page.notice)
        self.assertEqual(page.evaluate(dict(symmetric(),B1=205.))[0],{'B1':205.})
