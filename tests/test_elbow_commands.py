"""Create and edit through the normal command handlers with an injectable catalogue."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from razvertka import commands
from razvertka.catalog import application_catalog
from razvertka.composite.create import create
from razvertka.composite.inspect import capture
from razvertka.elements.elbow_01.adapter import Elbow
from razvertka.elements.elbow_01.form import resize_seams
from tests.elbow_cases import nominal
from tests.kit_fake import FakeBackend


class ElbowCommands(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.b, self.element = FakeBackend(), Elbow()
        self.catalog = application_catalog()
        if not any(e.key == self.element.key for e in self.catalog.list_ready()):
            self.catalog.register_composite(self.element)
        self.doc = NS(DocumentType=5, PathName='', Name='Отвод.a3d')
        self.session = NS(document=self.doc, assert_current=Mock(), _check=Mock())
        self.enterContext(patch.object(commands, 'connect', return_value=nullcontext(self.session)))
        self.enterContext(patch('razvertka.composite.commands.backend_for', return_value=self.b))
        self.read = self.enterContext(patch('razvertka.composite.commands.read_envelope'))
        self.ask, self.report = Mock(), Mock()

    def execute(self, mode='edit'):
        return commands.execute(NS(mode=mode), self.ask, self.report, catalog=self.catalog)

    def existing(self, role):
        create(self.b, self.element, nominal(), self.parent, 'Отвод')
        self.b.saves.clear()
        self.b.active_role = role
        self.doc.DocumentType = 5 if role == 'root' else 4
        self.doc.Name = self.b.paths[role].name
        self.doc.PathName = str(self.b.paths[role])
        self.read.return_value = self.b.records[role]
        return self.element.form(capture(self.b, self.element))

    def test_page_and_resize(self):
        page = self.element.form()
        self.assertEqual(page.inputs, nominal())
        self.assertFalse(page.native_flat)
        answer, hint, layout = page.evaluate(dict(page.inputs, B3='22,5'))
        self.assertEqual(answer['B3'], 22.5)
        self.assertIn('15°', hint)
        self.assertEqual(len(layout.joints), 3)
        angles = {'B1':'12', 'B2':'25', 'B3':'37', 'B4':'55'}
        self.assertEqual(resize_seams(angles, 3), dict(angles, B4='90', B5='55'))
        self.assertEqual(resize_seams(angles, 1), {'B1':'12','B2':'25','B3':'55'})
        with self.assertRaises(ValueError):
            page.evaluate(dict(nominal(), m=0))

    def test_create_variable_kit(self):
        self.ask.side_effect = [(self.element.key, nominal(3), False), (self.parent, 'Отвод'), True]
        result = self.execute('create')
        self.assertEqual(result.code, 'CREATED', result.message)
        self.assertEqual(len(result.paths), 6)
        for path in result.paths:
            self.assertTrue(path.is_file())
            self.assertIn(str(path), self.ask.call_args.args[1])
            self.assertIn(str(path), self.report.call_args.args[1])

    def test_typing_two_digits_keeps_hidden_sectors_by_role(self):
        from razvertka.elements.elbow_01.form import ElbowControls
        def rebuild(values):
            controls.variables = {k: NS(get=lambda v=v: v) for k,v in values.items()}
        controls = ElbowControls.__new__(ElbowControls)
        controls.count = 2
        controls.saved_angles = {}
        controls.changed = Mock()
        controls.rebuild = rebuild
        controls.fields = {'m':Mock()}
        rebuild(dict(B1='12', B2='35', B3='143,5', B4='55'))
        for text in ('', '1', '12'):
            controls.fields['m'].get.return_value = text
            controls.resize()
        result = {k:v.get() for k,v in controls.variables.items()}
        self.assertEqual(result['B3'], '143,5')
        self.assertEqual(result['B4'], '90')
        self.assertEqual(result['B14'], '55')
        self.assertEqual(result['B2'], '35')

    def test_cancel_or_unsupported_mode(self):
        for response in (None, (self.element.key, nominal(), True),
                         (self.element.key, nominal(), False, ('DXF',))):
            self.ask.return_value = response
            self.assertIn(self.execute('create').code, ('CANCELLED','INVALID_INPUT'))
            self.assertFalse(self.b.saves)
            self.assertFalse(list(self.parent.iterdir()))

    def test_root_locked_count(self):
        page = self.existing('root')
        self.assertNotIn('m', page.editable)
        with self.assertRaises(ValueError):
            page.evaluate(nominal(1))
        self.ask.return_value = (self.element.key, nominal(1), False)
        self.assertEqual(self.execute().code, 'INVALID_INPUT')
        self.assertFalse(self.b.saves)
        values, _, _ = page.evaluate(dict(page.inputs, A='72', B4='65,5'))
        self.ask.side_effect = [(self.element.key, values, False), True]
        result = self.execute()
        self.assertEqual(result.code, 'UPDATED', result.message)
        self.assertEqual(self.b.records['root'].inputs['m'], 2)
        self.assertEqual(self.b.records['root'].inputs['B4'], 65.5)

    def test_child_edit_fields_and_forgery(self):
        page = self.existing('sector02')
        self.assertEqual(page.editable, ('B3',))
        self.assertIn('сектор 02', page.notice.lower())
        for values in ({'B2':20.}, {'A':75.}, dict(nominal(), L1=5., B3=35.)):
            self.ask.return_value = (self.element.key, values, False)
            self.assertEqual(self.execute().code, 'FORBIDDEN')
            self.assertFalse(self.b.saves)
        accepted, _, _ = page.evaluate(dict(page.inputs, B3='35,5'))
        self.assertEqual(accepted, {'B3':35.5})
        self.ask.side_effect = [(self.element.key, accepted, False), True]
        self.assertEqual(self.execute().code, 'UPDATED')
        self.assertEqual(self.b.rebuilt, ['sector02'])
        self.assertEqual(self.b.active_role, 'sector02')

    def test_size_conflict_demands_explicit_input(self):
        self.existing('root')
        self.b.change('sector02', H=230.)
        page = self.element.form(capture(self.b, self.element))
        self.assertIsNone(page.inputs['R'])
        self.assertIn('радиус', page.notice.lower())
        with self.assertRaises(ValueError):
            page.evaluate(page.inputs)
        answer, _, _ = page.evaluate(nominal())
        self.assertEqual(answer, nominal())

    def test_long_kit_confirmation_retains_every_path(self):
        from razvertka.ui.window import _question
        prompt = '\n'.join(str(self.parent/f'Сектор {i}.m3d') for i in range(1, 102))
        root = Mock()
        with patch('razvertka.ui.window.messagebox.askokcancel') as simple, \
             patch('razvertka.ui.window._long_question', return_value=False) as scroll:
            self.assertFalse(_question(root, 'confirm', prompt))
            scroll.assert_called_once_with(root, 'Сохранение комплекта', prompt)
            simple.assert_not_called()
            simple.return_value = True
            self.assertTrue(_question(root, 'confirm', 'Создать комплект?'))
            simple.assert_called_once_with('Сохранение комплекта', 'Создать комплект?',
                                           parent=root, default='cancel')
