from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from razvertka.elements.shaped_rect.adapter import RectangularPipe
from razvertka.elements.shaped_rect.form import SectionControls
from tests.test_rectangular import nominal


class RectanglePage(TestCase):
    def setUp(self):
        self.e = RectangularPipe()

    def test_control_dimensions_and_preview(self):
        page = self.e.form()
        self.assertFalse(page.editing)
        self.assertEqual(page.inputs, nominal())
        self.assertEqual(tuple(page.inputs)[:-1], self.e.dimensions)
        self.assertIn('702,984', page.hint(page.profile(),False))
        self.assertIn('196 × 156', page.hint(page.profile(),False))
        values = ['196','156','300','8','2','6','0','15','10']
        p = page.parse(values, inner=True)
        self.assertEqual(p, page.profile())
        self.assertIn('200 × 160', page.hint(p,True))
        canvas = Mock()
        canvas.winfo_width.return_value = 300
        canvas.winfo_height.return_value = 350
        page.draw(canvas,p,True)
        labels = {c.kwargs.get('text') for c in canvas.create_text.call_args_list}
        self.assertTrue({'A','B','H','C1','C2','L'}<=labels, labels)
        with self.assertRaises(ValueError):
            page.parse(values[:6]+['68','15','10'], inner=True)

    def test_switch_basis_in_creation_and_edit_without_intermediate_drift(self):
        c = SectionControls.__new__(SectionControls)
        c.page = self.e.form()
        c.params = p = c.page.profile()
        c.fields = {k:Mock() for k in self.e.dimensions}
        def not_ready(*_):
            c.params = None
        c.fields['A'].set.side_effect = not_ready
        c.changed = Mock()
        for c.editing in (False,True):
            for inner in (True, False):
                c.inner = NS(get=lambda:inner)
                c.params = p
                c.switch_basis()
                c.fields['A'].set.assert_called_with('196' if inner else '200')
                c.fields['B'].set.assert_called_with('156' if inner else '160')
                c.fields['Rv'].set.assert_not_called()

    def test_invalid_height_prevents_reinterpreting_sides_at_creation(self):
        controls = SectionControls.__new__(SectionControls)
        controls.page = self.e.form()
        controls.inner = NS(get=lambda: False)
        controls.editing = False
        controls.radios = [Mock(), Mock()]
        controls.draw = Mock()
        fields = controls.fields = {k:Mock() for k in self.e.dimensions}
        for name, field in fields.items():
            field.get.return_value = str(nominal()[name])
        fields['H'].get.return_value = ''
        with self.assertRaises(ValueError):
            controls.read()
        for button in controls.radios:
            button.state.assert_called_with(['disabled'])
        fields['H'].get.return_value = '300'
        controls.read()
        for button in controls.radios:
            button.state.assert_called_with(['!disabled'])
        self.assertEqual((controls.params.A, controls.params.B), (200.,160.))

    def test_read_measured_units_and_disable_failed_measurements(self):
        m = NS(**nominal(A=215.,B=140.,C1=20.),complete=True,errors={},
               changes={'A':(200.,215.),'B':(160.,140.),'C1':(15.,20.)})
        page = self.e.form(m)
        self.assertEqual(page.inputs['A'],215.)
        self.assertIn('215 мм',page.notice)
        self.assertIn('140 мм',page.notice)
        self.assertIn('20°',page.notice)
        m.complete=False
        m.errors['model']='Неверный профиль'
        page=self.e.form(m)
        self.assertIsNone(page.profile())
        self.assertIn('Неверный профиль',page.notice)
