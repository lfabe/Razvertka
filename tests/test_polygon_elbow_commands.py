"""Command routing and the two distinct radii of a polygonal elbow."""
from unittest import TestCase

from razvertka.elements.elbow_03.adapter import PolygonElbow
from tests.polygon_elbow_cases import nominal
from tests.test_rect_elbow_commands import SectionCommandFixture


class PolygonElbowCommands(SectionCommandFixture,TestCase):
    adapter = PolygonElbow
    defaults = staticmethod(nominal)

    def test_change_basis_keeps_turn_radius_and_preview(self):
        page = self.element.form()
        self.assertEqual(page.inputs,nominal())
        fields = dict(page.inputs,R0='100,0')
        changes = page.convert(fields,'circumscribed')
        self.assertEqual(changes.keys(),{'R0'})
        self.assertAlmostEqual(changes['R0'],115.47005383792515)
        cfg = dict(fields,basis='circumscribed',**changes)
        values,hint,layout = page.evaluate(cfg)
        self.assertEqual(values['R'],300.)
        self.assertEqual(values['n'],6)
        self.assertAlmostEqual(layout.members[0].inputs['R'],changes['R0'])
        self.assertIn('P',hint)
        self.assertAlmostEqual(page.convert(cfg,'inscribed')['R0'],100.)
        with self.assertRaises(ValueError):
            page.evaluate(dict(cfg,n=7))
        with self.assertRaises(ValueError):
            page.convert(dict(cfg,n='5'),'inscribed')

    def test_create_then_edit_from_member(self):
        self.ask.side_effect = [(self.element.key,nominal(1),False),(self.parent,'Отвод'),True]
        response = self.execute('create')
        self.assertEqual(response.code,'CREATED',response.message)
        self.assertEqual(len(response.paths),4)
        self.b.active_role = 'outlet'
        self.doc.DocumentType = 4
        self.doc.Name = self.b.paths['outlet'].name
        self.doc.PathName = str(self.b.paths['outlet'])
        self.read.return_value = self.b.records['outlet']
        self.ask.side_effect = [(self.element.key,dict(n=8),False)]
        self.assertEqual(self.execute().code,'FORBIDDEN')
        self.ask.side_effect = [(self.element.key,dict(P3=-8.),False),True]
        self.assertEqual(self.execute().code,'UPDATED')
        self.assertEqual(self.b.rebuilt,['outlet'])

    def test_root_changes_count_of_faces_only(self):
        page = self.existing('root')
        self.assertNotIn('m',page.editable)
        self.assertIn('n',page.editable)
        values,_,_ = page.evaluate(dict(page.inputs,n=4,P1='-4,5'))
        self.ask.side_effect = [(self.element.key,values,False),True]
        result = self.execute()
        self.assertEqual(result.code,'UPDATED',result.message)
        self.assertEqual(self.b.records['root'].inputs['n'],4)
        self.assertEqual(self.b.records['root'].inputs['P1'],-4.5)
