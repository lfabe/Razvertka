"""The transition page discloses the outside reference and measured changes."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.transition_01.adapter import Transition1


class TransitionPage(TestCase):
    def test_top_centre_corners_and_actual_dimensions(self):
        e = Transition1()
        page = e.form()
        self.assertEqual(page.inputs,dict(basis='outer',**vars(e.defaults)))
        self.assertEqual(page.bases,('outer',))
        self.assertIn('Наружные',page.basis_labels[0])
        values = dict(page.inputs,X='15,2',Y='-11,7',H='491',F='52')
        series = [values[key] for _,_,key in page.fields]
        result = page.parse(series,inner=False)
        self.assertEqual(result.inputs.X,15.2)
        self.assertEqual(result.inputs.Y,-11.7)
        self.assertEqual(result.inputs.H,491)
        self.assertIn('шва',page.hint(result,False))
        with self.assertRaises(ValueError):
            page.parse(series,inner=True)
        values['F'] = '5'
        with self.assertRaises(ValueError):
            page.parse([values[k] for _,_,k in page.fields],inner=False)
        observed = SimpleNamespace(**dict(page.inputs,A=312.,F=53.),complete=True,
                                   changes=dict(A=(300.,312.),F=(48.,53.)),errors={})
        updated = e.form(observed)
        self.assertIn('312 мм',updated.notice)
        self.assertIn('53°',updated.notice)
        self.assertEqual(updated.profile().inputs.A,312.)
        observed.errors = dict(model='Кромка потеряна')
        observed.complete = False
        self.assertIsNone(e.form(observed).profile())

    def test_elevation_plan_compass_and_seam(self):
        page = Transition1().form()
        for size in ((278,320),(389,365),(590,550)):
            canvas = Mock()
            canvas.winfo_width.return_value,canvas.winfo_height.return_value = size
            page.draw(canvas,page.profile(),False)
            self.assertTrue(canvas.create_oval.called)
            self.assertTrue(canvas.create_polygon.called)
            labels = {c.kwargs['text'] for c in canvas.create_text.call_args_list}
            self.assertLessEqual({'H','A','B','D','+X','+Y','F','R'},labels)
