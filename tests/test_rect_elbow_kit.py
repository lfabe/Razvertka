from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from razvertka.composite.create import create
from razvertka.composite.edit import edit
from razvertka.composite.inspect import capture, validate_change
from razvertka.composite.journal import pending
from razvertka.composite.model import KitError
from razvertka.composite.records import dump,load,match
from razvertka.composite.recovery import resume
from razvertka.elements.elbow_02.adapter import RectElbow
from tests.kit_fake import FakeBackend, PowerLoss
from tests.section_elbow_cases import nominal


class RectElbowKit(TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.backend = FakeBackend()
        self.element = RectElbow()
        self.inputs = nominal(P1=7.,P4=-5.)
        self.root = create(self.backend,self.element,self.inputs,self.parent,'Отвод 2')
        self.before = capture(self.backend,self.element)
        self.files = dict(self.before.files)
        self.content = self.data()

    def data(self):
        return {r:p.read_bytes() for r,p in self.files.items()}

    def test_member_only_changes_own_seam(self):
        snap,b = self.before,self.backend
        self.assertEqual(load(dump(self.root)),snap.root)
        match(self.root,dict(snap.children))
        self.assertFalse(snap.conflicts or snap.movements or snap.changes)
        self.assertEqual(len(self.files),5)
        with self.assertRaises(KitError):
            dump(replace(snap.root,inputs=nominal(3)))
        with self.assertRaises(KitError):
            validate_change(snap,nominal(1))
        b.active_role = 'sector02'
        part = capture(b,self.element)
        for k in ('P1','P2','P4','R','Rv','B','C'):
            with self.assertRaises(KitError):
                validate_change(part,{k:12.})
        self.assertEqual(self.data(),self.content)
        result = edit(b,part,dict(P3=-20.))
        self.assertEqual(result.code,'UPDATED')
        self.assertEqual(b.rebuilt,['sector02'])
        after = capture(b,self.element)
        self.assertEqual(after.actual['P3'],-20.)
        self.assertEqual(after.placements,snap.placements)
        for role,child in after.children.items():
            old = part.children[role].record
            self.assertEqual(child.record.features,old.features)
            self.assertEqual(child.record.instance,old.instance)
            self.assertEqual(child.record.revision,1+(role=='sector02'))
        for role,old in self.content.items():
            self.assertEqual((result.backup/self.files[role].name).read_bytes(),old)

    def test_root_and_member_sync(self):
        b = self.backend
        b.change('outlet',Rv=11.,changes={'Rv':(8.,11.)})
        b.active_role = 'inlet'
        snap = capture(b,self.element)
        self.assertIn('Rv',snap.conflicts)
        with self.assertRaises(KitError):
            validate_change(snap,{'P1':5.})
        b.active_role = 'root'
        snap = capture(b,self.element)
        target = dict(self.inputs,A=196.,B=156.,Rv=10.,basis='inner',R=345.,C=110.)
        self.assertEqual(edit(b,snap,target).code,'UPDATED')
        after = capture(b,self.element)
        self.assertFalse(after.movements or after.changes or after.conflicts)
        for k,v in target.items():
            self.assertAlmostEqual(after.actual[k],v)

    def test_midway_failure_recovers_all_files(self):
        b = self.backend
        b.crash = 'close:sector02'
        with self.assertRaises(PowerLoss):
            edit(b,self.before,dict(self.inputs,R=380.))
        folder = self.files['root'].parent
        self.assertIsNotNone(pending(folder))
        self.assertNotEqual(self.data(),self.content)
        result = resume(FakeBackend.restart(self.files['outlet']),folder,lambda _:True)
        self.assertEqual((result.code,result.revision),('RECOVERED',1))
        self.assertEqual(self.data(),self.content)
        self.assertIsNone(pending(folder))
