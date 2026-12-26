from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.shaped_flatoval.adapter import FlatOvalPipe
from tests.test_flatoval_readback import nominal


class FlatOvalPage(TestCase):
    def test_switch_inside_and_outside_and_draw(self):
        page = FlatOvalPipe().form()
        self.assertEqual(page.inputs,nominal())
        p = page.profile()
        self.assertEqual(page.basis_values(p,True),dict(A=156.,B=256.))
        self.assertIn('156 × 256',page.hint(p,False))
        self.assertIn('702,807',page.hint(p,False))
        self.assertIn('43,999',page.hint(p,False))
        inner = dict(page.inputs,**page.basis_values(p,True))
        self.assertEqual(p,page.parse([inner[k] for _,_,k in page.fields],inner=True))
        canvas = Mock()
        canvas.winfo_width.return_value = 310
        canvas.winfo_height.return_value = 345
        page.draw(canvas,p,True)
        labels = {el.kwargs['text'] for el in canvas.create_text.call_args_list}
        self.assertTrue({'A','B','C1','C2','L','H'}<=labels)

    def test_actual_input(self):
        data = nominal(A=162.,basis='inner')
        m = NS(**data,complete=True,changes={'A':(156.,162.)},errors={})
        page = FlatOvalPipe().form(m)
        self.assertIn('162 мм',page.notice)
        self.assertEqual(page.profile().A,166.)
        self.assertEqual(page.profile().B,264.)
        self.assertEqual(page.profile().Rv,81.)
        self.assertEqual(page.inputs,data)
