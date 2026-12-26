from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.shaped_polygon.adapter import PolygonPipe
from tests.test_polygon_readback import nominal


class PolygonPage(TestCase):
    def test_both_radius_modes_and_preview(self):
        page = PolygonPipe().form()
        self.assertEqual(page.inputs,nominal())
        p = page.profile()
        self.assertIn('Rb',page.hint(p,False))
        self.assertIn('686,522',page.hint(p,False))
        v = page.basis_values(p,True)
        self.assertAlmostEqual(v['R'],115.47005383792515)
        data = dict(page.inputs, **v)
        q = page.parse([data[k] for _,_,k in page.fields],inner=True)
        self.assertAlmostEqual(q.Rm,p.Rm)
        self.assertAlmostEqual(q.blank_length,p.blank_length)
        self.assertEqual(page.bases,('inscribed','circumscribed'))
        for second,label in ((True,'Rb'),(False,'Rm')):
            canvas = Mock()
            canvas.winfo_width.return_value = 300
            canvas.winfo_height.return_value = 350
            page.draw(canvas,p,second)
            labels = {c.kwargs['text'] for c in canvas.create_text.call_args_list}
            self.assertTrue({'H','C1','C2','L',label}<=labels,labels)
            self.assertNotIn('A',labels)
            self.assertTrue(canvas.create_oval.called)

    def test_range_includes_margin_both_in_hint_and_rejection(self):
        page = PolygonPipe().form()
        hint = page.hint(page.profile(),False)
        self.assertIn('45,960524',hint)
        with self.assertRaisesRegex(ValueError, '45,960524'):
            PolygonPipe().prepare(nominal(P=45.961))
        PolygonPipe().prepare(nominal(P=45.960))

    def test_measured_n_is_dimensionless(self):
        m = NS(**nominal(n=8,R=110.,basis='circumscribed'),complete=True,
               errors={},changes={'n':(6,8),'R':(100.,110.)})
        page = PolygonPipe().form(m)
        self.assertEqual(page.inputs['basis'],'circumscribed')
        self.assertIn('6 → 8',page.notice)
        self.assertNotIn('8 мм',page.notice)
        self.assertIn('110 мм',page.notice)
        self.assertEqual(page.profile().n,8)
        self.assertAlmostEqual(page.profile().Rb,110.)
