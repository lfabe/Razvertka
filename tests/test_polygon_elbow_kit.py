from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture, validate_change
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.records import dump, load, match
from razvertka.composite.recovery import resume
from razvertka.elements.elbow_03.adapter import PolygonElbow
from tests.kit_fake import FakeBackend, PowerLoss
from tests.polygon_elbow_cases import nominal


class PolygonKit(TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.b = FakeBackend()
        self.e = PolygonElbow()
        self.root = create(self.b,self.e,nominal(),self.parent,'Отвод 3')
        self.before = capture(self.b,self.e)

    def test_resize_polygon_and_turn_without_changing_identity(self):
        self.assertEqual(load(dump(self.root)),self.before.root)
        match(self.root,dict(self.before.children))
        self.assertFalse(self.before.conflicts or self.before.movements or self.before.changes)
        values = nominal(n=8,R0=120.,basis='circumscribed',C=120.,R=355.,L=7.,P1=-10.)
        self.assertEqual(edit(self.b,self.before,values).code,'UPDATED')
        updated = capture(self.b,self.e)
        self.assertFalse(updated.movements or updated.changes or updated.conflicts)
        for k,v in values.items():
            self.assertAlmostEqual(updated.actual[k],v)
        for role,child in updated.children.items():
            old,new = self.before.children[role].record,child.record
            self.assertEqual((old.instance,old.features),(new.instance,new.features))
            self.assertEqual(new.input['R'],120.)
            self.assertEqual(new.input['n'],8)
        self.b.active_role = 'outlet'
        member = capture(self.b,self.e)
        for k in ('n','R0','R','P1','basis'):
            with self.assertRaises(KitError):
                validate_change(member,{k:12.})
        self.b.rebuilt.clear()
        self.assertEqual(edit(self.b,member,dict(P4=9.)).code,'UPDATED')
        self.assertEqual(self.b.rebuilt,['outlet'])
        self.assertAlmostEqual(capture(self.b,self.e).actual['P4'],9.)

    def test_inspect_and_recover_failed_write(self):
        paths = dict(self.before.files)
        hashes = {r:p.read_bytes() for r,p in paths.items()}
        self.b.crash = 'close:sector02'
        with self.assertRaises(PowerLoss):
            edit(self.b,self.before,nominal(R=500.,n=4,R0=155.))
        self.assertNotEqual(paths['sector01'].read_bytes(),hashes['sector01'])
        folder = paths['root'].parent
        self.assertIsNotNone(pending(folder))
        restored = resume(FakeBackend.restart(paths['inlet']),folder,lambda _:True)
        self.assertEqual(restored.code,'RECOVERED')
        self.assertEqual(hashes,{r:p.read_bytes() for r,p in paths.items()})
        self.assertIsNone(pending(folder))
