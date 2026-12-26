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
from razvertka.elements.elbow_02.adapter import RectElbow
from razvertka.elements.elbow_01.form import resize_seams
from tests.section_elbow_cases import nominal
from tests.kit_fake import FakeBackend


class SectionCommandFixture:
    adapter = RectElbow
    defaults = staticmethod(nominal)

    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.b, self.element = FakeBackend(), self.adapter()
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
        create(self.b, self.element, self.defaults(), self.parent, 'Отвод')
        self.b.saves.clear()
        self.b.active_role = role
        self.doc.DocumentType = 5 if role == 'root' else 4
        self.doc.Name = self.b.paths[role].name
        self.doc.PathName = str(self.b.paths[role])
        self.read.return_value = self.b.records[role]
        return self.element.form(capture(self.b, self.element))


class RectElbowCommands(SectionCommandFixture,unittest.TestCase):
    def test_preview_positions_and_conversion(self):
        page = self.element.form()
        self.assertEqual(page.inputs,nominal())
        self.assertFalse(page.native_flat)
        answer,hint,layout = page.evaluate(dict(page.inputs,P3='-12,5'))
        self.assertEqual(answer['P3'],-12.5)
        self.assertIn('15°',hint)
        self.assertIn('P',hint)
        self.assertEqual(layout.members[2].inputs['P'],-12.5)
        self.assertEqual(page.convert(dict(page.inputs,s='2,5'),'inner'),dict(A=195.,B=155.))
        self.assertEqual(page.convert(dict(page.inputs,A=196.,B=156.,basis='inner'),'outer'),
                         dict(A=200.,B=160.))
        with self.assertRaises(ValueError):
            page.convert(dict(page.inputs,A=''),'inner')
        with self.assertRaises(ValueError):
            page.evaluate(dict(page.inputs,P3='64'))
        with self.assertRaises(ValueError):
            page.evaluate(dict(page.inputs,R='102'))

    def test_resize_by_role(self):
        page = self.element.form()
        saved = {}
        positions = dict(P1='11',P2='-2',P3='-7,2',P4='4')
        def resize(values,count):
            return resize_seams(values,count,saved,page.positions,page.new_seam)
        three = resize(positions,1)
        self.assertEqual(three,dict(P1='11',P2='-2',P3='4'))
        more = resize(three,12)
        self.assertEqual(more['P14'],'4')
        self.assertEqual(more['P4'],'0')
        self.assertEqual(resize(more,2),positions)

    def test_create_variable_kit(self):
        self.ask.side_effect = [(self.element.key, nominal(3), False), (self.parent, 'Отвод'), True]
        result = self.execute('create')
        self.assertEqual(result.code, 'CREATED', result.message)
        self.assertEqual(len(result.paths), 6)
        for path in result.paths:
            self.assertTrue(path.is_file())
            self.assertIn(str(path), self.ask.call_args.args[1])
            self.assertIn(str(path), self.report.call_args.args[1])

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
        values, _, _ = page.evaluate(dict(page.inputs, C='72', P4='-23,5'))
        self.ask.side_effect = [(self.element.key, values, False), True]
        result = self.execute()
        self.assertEqual(result.code, 'UPDATED', result.message)
        self.assertEqual(self.b.records['root'].inputs['m'], 2)
        self.assertEqual(self.b.records['root'].inputs['P4'], -23.5)

    def test_child_edit_fields_and_forgery(self):
        page = self.existing('sector02')
        self.assertEqual(page.editable, ('P3',))
        self.assertIn('сектор 02',page.notice.lower())
        self.assertIn('смещение',page.notice.lower())
        for values in ({'P2':20.}, {'A':75.}, dict(nominal(), L1=5., P3=35.)):
            self.ask.return_value = (self.element.key, values, False)
            self.assertEqual(self.execute().code, 'FORBIDDEN')
            self.assertFalse(self.b.saves)
        accepted, _, _ = page.evaluate(dict(page.inputs, P3='35,5'))
        self.assertEqual(accepted, {'P3':35.5})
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
