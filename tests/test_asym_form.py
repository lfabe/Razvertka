"""Tee 255 input fields, seam permissions and independent diameter corrections."""
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.tee_05.adapter import Tee5
from razvertka.elements.tee_05.form import change_basis
from .asym_cases import unequal,shifted
from .test_asym_joint import capture


class AsymFormTest(TestCase):
    def test_angle_step_and_both_reference_dimensions(self):
        page = Tee5().form()
        self.assertEqual(page.inputs,unequal())
        self.assertEqual(page.editable,('basis',*Tee5.fields))
        values,hint,layout = page.evaluate(dict(shifted(),s='1,5'))
        self.assertEqual(values,shifted())
        for item in ('27,72°','5,237','0,121'):
            self.assertIn(item,hint)
        canvas = Mock()
        page.draw(canvas,394,366,layout)
        texts = [r.kwargs['text'] for r in canvas.create_text.call_args_list]
        for key in ('Dtr','dtr','dp','Ltr','Lp','Ar'):
            self.assertIn(key,texts)
        self.assertEqual(len([s for s in texts if s.startswith('B')]),2)
        # The Lp dimension must end in the elevation, above the seam view.
        for line in canvas.create_line.call_args_list:
            if line.kwargs.get('arrow')=='both':
                self.assertLess(max(line.args[1::2]),366-126-4)
        with self.assertRaisesRegex(ValueError,'шов|Шов'):
            page.evaluate(dict(unequal(),B1=30.))

    def test_normal_thickness_on_each_arm(self):
        v = unequal()
        diameters = change_basis(v,'inner')
        self.assertEqual(len(diameters),3)
        for a,b in zip(diameters,(295.939108,155.939108,135.909824)):
            self.assertAlmostEqual(a,b,places=5)
        converted = dict(v,basis='inner',Dtr=diameters[0],dtr=diameters[1],dp=diameters[2])
        for x,k in zip(change_basis(converted,'outer'),('Dtr','dtr','dp')):
            self.assertAlmostEqual(x,v[k],places=7)

    def test_only_inclined_seam(self):
        snap = replace(capture(unequal()),files={'root':Path('Тройник.a3d')})
        page = Tee5().form(snap)
        self.assertEqual(page.editable,('B2',))
        self.assertIn('только угол',page.notice)
        values,hint,_ = page.evaluate(dict(unequal(),B2=205.))
        self.assertEqual(values,{'B2':205.})
        self.assertIn('наклонный',hint.lower())
        self.assertIn('0,246',hint)
