"""Dynamic seam selector and dimension labels of the reducing elbow."""
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.elbow_01.form import resize_seams
from razvertka.elements.elbow_04.adapter import Diffuser
from .diffuser_cases import diffuser,resized
from .test_diffuser_reader import capture


class DiffuserPage(TestCase):
    def test_drawing_dimensions_seams_and_converted_end_sizes(self):
        page = Diffuser().form()
        self.assertEqual(page.inputs,diffuser())
        self.assertEqual(page.convert(dict(page.inputs,s='2,5'),'inner'),dict(D=295.,d=155.))
        self.assertEqual(page.editable,Diffuser().editable_fields('root',diffuser()))
        self.assertEqual(set(page.labels),{'D','d','s','L','R','C','l1','l4','m'})
        data,hint,layout = page.evaluate(dict(resized(),s='1,5'))
        self.assertEqual(data,resized())
        for value in ('4,706°','8,765°','459,324','−162,508','−271,24','396,377'):
            self.assertIn(value,hint)
        for count in (1,2,3):
            data,hint,layout = page.evaluate(diffuser(count))
            canvas = Mock()
            page.diagram(canvas,425,396,layout,'sector01')
            self.assertEqual(canvas.create_polygon.call_count,count+2)
            labels = [r.kwargs['text'] for r in canvas.create_text.call_args_list]
            for field in ('D','d','R','C','l4','l1'):
                self.assertIn(field,labels)
            self.assertTrue(any(s.startswith('B2') for s in labels))
        with self.assertRaisesRegex(ValueError,'конических секторов'):
            page.evaluate(dict(diffuser(),m='1,1'))
        with self.assertRaises(ValueError):
            page.evaluate(dict(diffuser(),D=160.))
        saved = {}
        new = resize_seams(dict(B1='105',B2='85',B3='74'),3,saved)
        self.assertEqual(new,dict(B1='105',B2='85',B3='90',B4='90',B5='74'))

    def test_seam_only_from_sheet_and_fixed_composition_from_root(self):
        for role in ('root','sector02','inlet','outlet'):
            m = replace(capture(diffuser(),role),files={'root':Path('Отвод 274.a3d')})
            page = Diffuser().form(m)
            self.assertNotIn('m',page.editable)
            if role=='root':
                self.assertIn('l4',page.editable)
                with self.assertRaises(ValueError):
                    page.evaluate(diffuser(2))
            else:
                key = {'sector02':'B3','inlet':'B1','outlet':'B5'}[role]
                self.assertEqual(page.editable,(key,))
                requested = {key:234.}
                data,hint,layout = page.evaluate({**diffuser(),**requested})
                self.assertEqual(data,requested)
                self.assertIn('только угол',page.notice)
