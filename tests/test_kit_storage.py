"""In-memory API7 doubles for linked documents. No COM or KOMPAS needed."""
from dataclasses import replace
import math
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from razvertka.composite.model import KitError
from razvertka.composite.records import dump, load
from razvertka.elements.cylinder_02 import model as oblique, reader as single_reader
from razvertka.elements.cylinder_03 import model as double, reader as double_reader
from razvertka.elements.transition_02.geometry import solve
from razvertka.kompas_v24 import storage, tree, update
from razvertka.kompas_v24.kit_session import Handle
from razvertka.kompas_v24.kit_storage import build_member, capture_member, read_envelope, write_envelope
from razvertka.record import RecordError, encode
from tests.duck_cases import records


class Document:
    def __init__(self, kind=4):
        self.DocumentType = kind
        self.ReadOnly = False
        self.PathName = ''
        self.part = Mock()
        self.ids = Mock()
        self.ids.FindObjectById.side_effect = lambda key, parent: key
        self.ids.GetObjectId.side_effect = lambda obj, parent: obj
        self.UserDataStoragesMng = Mock()
        self.group = Mock()
        self.store = Mock()
        self.variable = None
        self.raw = None
        self.UserDataStoragesMng.Item.side_effect = lambda p: self.group if self.raw is not None else None
        self.UserDataStoragesMng.Add.return_value = self.group
        self.group.Add.return_value = self.group.Item.return_value = self.store
        self.store.AddObject.side_effect = self.add
        self.store.GetObject.side_effect = lambda key: (storage.KEY, self.raw, 0)
        self.part.AddVariable.side_effect = self.revise
        self.part.Variable.side_effect = lambda a, b, name: self.variable
        self.TopPart = self.part

    def add(self, owner, raw, key):
        self.raw = raw
        return 0

    def revise(self, name, revision, note):
        self.variable = NS(Value=revision, Note=note)
        return self.variable

    @staticmethod
    def query(obj, interface):
        if interface == 'IKompasDocument1':
            return obj.ids
        return obj


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.root, kids = records()
        self.child = kids['left']
        self.doc = Document()
        self.assembly = Document(5)
        self.enterContext(patch('ruled_lap_v24.WindowsCom', return_value=NS(query=Document.query)))

    def test_old_worker_cannot_edit(self):
        self.assertIsNone(read_envelope(self.doc))
        self.doc.UserDataStoragesMng.Add.assert_not_called()
        write_envelope(self.doc, self.child)
        self.assertEqual(read_envelope(self.doc), self.child)
        self.doc.group.Add.assert_called_once_with(storage.NAME)
        self.doc.store.AddObject.assert_called_once_with('', dump(self.child), storage.KEY)
        self.assertIsNone(self.doc.variable)
        with self.assertRaises(RecordError):
            storage.read_record(self.doc)
        with self.assertRaises(RecordError):
            storage.write_record(self.doc, replace(self.child.record, revision=2))

    def test_root_and_member_round_trip_with_distinct_revisions(self):
        for doc, first in ((self.assembly, self.root), (self.doc, self.child)):
            with self.subTest(kind=doc.DocumentType):
                write_envelope(doc, first)
                base = doc.raw
                for revision in (2, 3):
                    value = replace(first, revision=revision)
                    write_envelope(doc, value)
                    self.assertEqual(read_envelope(doc), value)
                    self.assertEqual(doc.raw, base)
                    self.assertEqual(doc.variable.Value, revision)
                    self.assertEqual(load(doc.variable.Note), value)
                doc.UserDataStoragesMng.Add.assert_called_once_with(doc.part)
                doc.part.AddVariable.assert_called_once()
                doc.store.SetObject.assert_not_called()
        self.assertEqual(read_envelope(self.doc).record.revision, 1)
        with self.assertRaises(RecordError):
            storage.read_record(self.doc)

    def test_only_explicit_repair_can_change_id_without_geometry_revision(self):
        record = self.child.record
        child = replace(self.child, revision=2, record=replace(
            record, features=dict(record.features, profile='new')))
        link, *rest = self.root.links
        root = replace(self.root, revision=2, links=(replace(link, file='renamed.m3d'), *rest))
        for doc, old, new in ((self.doc, self.child, child), (self.assembly, self.root, root)):
            write_envelope(doc, old)
            with self.assertRaises(storage.StorageError):
                write_envelope(doc, new)
            write_envelope(doc, new, repairing=True)
            self.assertEqual(read_envelope(doc), new)
            write_envelope(doc, replace(new, revision=3))

    def test_standalone_is_never_migrated_or_used_as_an_envelope(self):
        self.doc.raw = encode(self.child.record)
        self.assertIsNone(read_envelope(self.doc))
        with self.assertRaises(storage.StorageError):
            write_envelope(self.doc, self.child)
        self.assertEqual(storage.read_record(self.doc), self.child.record)
        self.doc.variable = NS(Value=2, Note=dump(replace(self.child, revision=2)))
        with self.assertRaises((RecordError, storage.StorageError)):
            read_envelope(self.doc)
        self.doc.part.AddVariable.assert_not_called()

    def test_routing_validates_the_same_payload_it_identified(self):
        self.doc.raw = encode(self.child.record)
        self.doc.store.GetObject.side_effect = [
            (storage.KEY, '{"schema":1,"broken":true}', 0),
            (storage.KEY, self.doc.raw, 0),
        ]
        with self.assertRaises(RecordError):
            read_envelope(self.doc)
        self.doc.store.GetObject.assert_called_once_with(storage.KEY)

    def test_reject_wrong_document_readonly_or_existing_variable(self):
        for doc, first in ((self.assembly, self.child), (self.doc, self.root),
                           (self.doc, replace(self.child, revision=2)),
                           (self.doc, replace(self.child, record=replace(self.child.record, revision=2)))):
            with self.assertRaises(storage.StorageError):
                write_envelope(doc, first)
        self.doc.ReadOnly = True
        with self.assertRaises(storage.StorageError):
            write_envelope(self.doc, self.child)
        self.doc.ReadOnly = False
        self.doc.variable = NS(Value=1, Note='other')
        with self.assertRaises(storage.StorageError):
            write_envelope(self.doc, self.child)
        self.assertEqual(self.doc.variable.Note, 'other')
        self.doc.UserDataStoragesMng.Add.assert_not_called()

    def test_corrupt_base_or_revision_cannot_be_replaced(self):
        write_envelope(self.doc, self.child)
        next_child = replace(self.child, revision=2)
        for note, number in (('{', 2), (encode(self.child.record), 2), (dump(next_child), 3),
                             (dump(replace(next_child, parent=str(uuid4()))), 2),
                             (dump(self.child), 1)):
            self.doc.variable = NS(Value=number, Note=note)
            with self.subTest(number=number), self.assertRaises((KitError, storage.StorageError)):
                write_envelope(self.doc, replace(self.child, revision=3))
            self.assertEqual((self.doc.variable.Note, self.doc.variable.Value), (note, number))
        self.doc.raw = '{'
        self.doc.variable = NS(Value=2, Note=dump(next_child))
        with self.assertRaises((KitError, storage.StorageError)):
            read_envelope(self.doc)
        self.assertEqual(self.doc.store.AddObject.call_count, 1)

    def test_invalid_transition_or_broken_link_is_rejected_before_write(self):
        write_envelope(self.doc, self.child)
        updated = replace(self.child, revision=2)
        rec = self.child.record
        for broken in (self.child, replace(updated, revision=3), replace(updated, role='right'),
                       replace(updated, parent=str(uuid4())), replace(updated, root_file='other.a3d'),
                       replace(updated, record=replace(rec, instance=str(uuid4()))),
                       replace(updated, record=replace(rec, revision=3)),
                       replace(updated, record=replace(rec, input=dict(rec.input, B=45.)))):
            with self.assertRaises(storage.StorageError):
                write_envelope(self.doc, broken)
        self.doc.ids.FindObjectById.side_effect = lambda *args: None
        with self.assertRaises(storage.MissingLink):
            write_envelope(self.doc, updated)
        self.doc.part.AddVariable.assert_not_called()

    def test_root_rejects_substitution_of_the_assembly_or_a_member(self):
        write_envelope(self.assembly, self.root)
        link, *others = self.root.links
        for change in (dict(instance=str(uuid4())),
                       dict(links=(replace(link, instance=str(uuid4())), *others))):
            with self.assertRaises(storage.StorageError):
                write_envelope(self.assembly, replace(self.root, revision=2, **change))
        self.assembly.part.AddVariable.assert_not_called()

    def test_successful_api_return_requires_actual_readback(self):
        self.doc.store.AddObject.side_effect = lambda *args: 0
        with self.assertRaises(storage.StorageError):
            write_envelope(self.doc, self.child)


class BuilderTests(unittest.TestCase):
    """Run both build_trimmed paths and real readers with synthetic arcs and sketch edges."""

    def setUp(self):
        self.root, self.children = records()
        self.members = solve(dict(self.root.inputs)).members
        self.owner = NS(_exclusive=True, _editing=False, recovery_unverified=False, assert_bound=Mock())
        self.app = NS(EnableTaskAccess=False, Documents=Mock(), ExecuteKompasCommand=Mock(),
                      IsKompasCommandEnable=Mock(return_value=True))
        api = NS(query=Document.query, fit=Mock())
        for module in (tree, update, oblique, single_reader, double_reader):
            self.enterContext(patch.object(module, 'WindowsCom', return_value=api))
        self.enterContext(patch('ruled_lap_v24.WindowsCom', return_value=api))
        self.enterContext(patch.object(tree, '_inspect', side_effect=self.inspect))
        self.enterContext(patch.object(oblique, 'create_shell', side_effect=self.shell))
        self.enterContext(patch.object(oblique, 'change_shell',
                                       side_effect=lambda com, ctx, *args: ctx.mark()))
        self.enterContext(patch.object(oblique, 'check_bodies'))
        self.flat = Mock()
        for mod, reader in ((oblique, single_reader), (double, double_reader)):
            self.enterContext(patch.object(mod, 'trim', side_effect=self.trim))
            self.enterContext(patch.object(mod, 'check_folded', return_value=object()))
            self.enterContext(patch.object(mod, 'check_development', self.flat))
            self.enterContext(patch.object(reader, 'shell_arcs', side_effect=self.arcs))

    def handle(self, member):
        doc = Document()
        doc.Reference = 32
        doc.Application = self.app
        doc.EnableUndo = True
        doc.ids.IsActiveProcessRunning = doc.UndoContainer = False
        doc.RebuildDocument = Mock(return_value=True)
        doc.part.Objects.return_value = ()
        doc.part.SheetMetalBendUnfoldParameters = NS(Unfold=False, IsCreated=True, UpdateParam=lambda: True)
        doc.objects = {}
        doc.ids.GetObjectId.side_effect = lambda obj, part: obj.uid
        doc.ids.FindObjectById.side_effect = lambda key, part: doc.objects.get(key)
        return Handle(self.owner, member.role, doc, None, 20, doc.Reference, object())

    @staticmethod
    def shell(com, part, container, p, plane):
        return dict(profile=NS(Reference=1), shell=NS(Reference=2))

    @staticmethod
    def trim(com, context, part, p, roles):
        doc = context.session.document
        doc.geometry = p
        roles['shell'].geometry = p
        if hasattr(p, 'rotation'):
            contours = [p.contour(False), p.contour(True)]
            roles.setdefault('lowerPlane', NS(Reference=7))
        else:
            contours = [[(x, 0., z) for x, z in p.contour()]]
        for i, points in enumerate(contours):
            name = ('slope', 'lower')[i]
            sketch = roles.setdefault(name+'Sketch', NS(Reference=3+2*i))
            edges = [NS(IsSketchEdge=True, IsStraight=True,
                        GetPoint=lambda first, a=a, b=b: (True, *(a if first else b)))
                     for a, b in zip(points, points[1:]+points[:1])]
            sketch.ModelObjects = lambda kind, edges=edges: edges
            roles.setdefault(name+'Cut', NS(Reference=4+2*i, Depth=lambda side: 500.,
                                             ExtrusionType=lambda side: 0))
        for role, obj in roles.items():
            obj.uid = f'id-{role}'
            obj.ModelObjectType = tree.DOUBLE_TYPES[role]
            doc.objects[obj.uid] = obj
        part.Objects.return_value = list(roles.values())

    @staticmethod
    def arcs(com, snapshot, values):
        p = snapshot.roles['shell'].geometry
        values.update(s=p.thickness, H=p.stock)
        return [((*a['center'], 0.), a['radius'], a['radius']*math.radians(a['sweep_deg']),
                 [(*a['start'], 0.), (*a['end'], 0.)]) for a in p.profile()]

    @staticmethod
    def inspect(doc, roles, record):
        flat = doc.part.SheetMetalBendUnfoldParameters.Unfold
        return tree.TreeSnapshot(roles, tree._role_types(record), {}, {}, flat, {}, (), ())

    def create(self, member):
        h = self.handle(member)
        record = build_member(h, member, None)
        self.assertIsNone(h.document.raw)
        self.assertIsNone(h.document.variable)
        child = replace(self.children[h.role], record=record)
        write_envelope(h.document, child)
        return h, child

    def test_three_independent_creations_and_seam_edits(self):
        instances = set()
        for member, count in zip(self.members, (4, 7, 4)):
            with self.subTest(role=member.role):
                h, child = self.create(member)
                instances.add(child.record.instance)
                self.assertEqual(len(child.record.features), count)
                before = capture_member(h, child)
                self.assertAlmostEqual(before.measurement.B, 90.)
                changed = replace(member, inputs=dict(member.inputs, B=42.))
                result = build_member(h, changed, before)
                self.assertEqual(read_envelope(h.document), child)
                self.assertEqual(result.instance, child.record.instance)
                self.assertEqual(result.features, child.record.features)
                self.assertEqual(result.revision, 2)
                current = replace(child, revision=2, record=result)
                write_envelope(h.document, current)
                after = capture_member(h, current)
                self.assertAlmostEqual(after.measurement.B, 42.)
                self.assertFalse(after.measurement.unfolded)
                self.assertEqual(h.document.RebuildDocument.call_count, 2)
                self.assertFalse(h.document.UndoContainer)
                self.assertFalse(self.app.EnableTaskAccess)
                self.assertFalse(self.owner._editing)
        self.assertEqual(len(instances), 3)
        self.assertEqual(self.flat.call_count, 12)
        self.app.Documents.Add.assert_not_called()
        self.app.ExecuteKompasCommand.assert_not_called()

    def test_reject_nonempty_or_reused_document_and_wrong_role(self):
        member = self.members[0]
        h = self.handle(member)
        h.document.part.Objects.return_value = [NS(ModelObjectType=26)]
        with self.assertRaises((KitError, update.UpdateError, storage.StorageError)):
            build_member(h, member, None)
        self.assertIsNone(h.document.raw)
        self.assertFalse(h.document.objects)
        h = self.handle(member)
        with self.assertRaises((KitError, update.UpdateError, storage.StorageError)):
            build_member(h, self.members[-1], None)
        build_member(h, member, None)
        with self.assertRaises((KitError, update.UpdateError, storage.StorageError)):
            build_member(h, member, None)
        self.assertEqual(self.flat.call_count, 2)

    def test_blank_v24_includes_edges_and_vertices_of_the_default_axes(self):
        m = self.members[0]
        h = self.handle(m)
        defaults = {k: NS(ModelObjectType=k, Reference=k) for k in tree.DEFAULTS}
        h.document.part.DefaultObject.side_effect = defaults.get
        axes = [NS(ModelObjectType=k, Reference=100+i, Owner=defaults[owner])
                for i, (k, owner) in enumerate(zip((7,)*3+(8,)*4, (71,72,73,4,71,72,73)))]
        h.document.part.Objects.return_value = axes + [NS(ModelObjectType=6)]
        with self.assertRaises(storage.StorageError):
            build_member(h, m, None)
        h.document.part.Objects.return_value = axes
        build_member(h, m, None)

    def test_blank_part_accepts_only_the_actual_default_object_of_each_kind(self):
        member = self.members[0]
        h = self.handle(member)
        origin = NS(ModelObjectType=tree.DEFAULTS[0], Reference=100)
        dispatch = object()
        h.document.part.DefaultObject.return_value = dispatch
        h.document.part.Objects.return_value = [origin]

        def query(obj, interface):
            if obj is dispatch and interface == 'IModelObject':
                return NS(Reference=101 if substituted else origin.Reference)
            return Document.query(obj, interface)

        with patch.object(update.WindowsCom(), 'query', side_effect=query):
            substituted = True
            with self.assertRaises(storage.StorageError):
                build_member(h, member, None)
            self.assertFalse(h.document.objects)
            substituted = False
            build_member(h, member, None)
        self.assertEqual(self.flat.call_count, 2)

    def test_missing_role_and_stale_envelope_are_not_rebuilt(self):
        member = self.members[1]
        h, child = self.create(member)
        before = capture_member(h, child)
        feature = child.record.features['lowerCut']
        cut = h.document.objects.pop(feature)
        with self.assertRaises(tree.MissingRole):
            capture_member(h, child)
        h.document.objects[feature] = cut
        write_envelope(h.document, replace(child, revision=2))
        with self.assertRaises((KitError, update.UpdateError, storage.StorageError)):
            build_member(h, replace(member, inputs=dict(member.inputs, B=1.)), before)
        self.assertEqual(self.flat.call_count, 2)

    def test_changed_while_measuring_and_wrong_role_are_rejected(self):
        h, child = self.create(self.members[0])
        with self.assertRaises((KitError, update.UpdateError, storage.StorageError)):
            capture_member(replace(h, role='right'), child)
        def tamper(*args):
            h.document.raw = dump(replace(child, parent=str(uuid4())))
            return self.arcs(*args)
        with patch.object(single_reader, 'shell_arcs', side_effect=tamper), self.assertRaises(
                (KitError, update.UpdateError, storage.StorageError)):
            capture_member(h, child)

    def test_no_change_does_not_advance_geometry_revision(self):
        m = self.members[0]
        h, child = self.create(m)
        self.assertEqual(build_member(h, m, capture_member(h, child)), child.record)
        self.assertEqual(self.flat.call_count, 2)

    def test_failure_rolls_back_geometry_and_checks_linked_record(self):
        m = self.members[1]
        h, child = self.create(m)
        before = capture_member(h, child)
        doc = h.document
        original = doc.geometry
        raw = doc.raw

        def undo(cmd, post):
            self.assertEqual((cmd, post), (update.UNDO, False))
            self.assertFalse(self.app.EnableTaskAccess)
            doc.geometry = doc.objects['id-shell'].geometry = original
            return False  # v24 may still perform the synchronous operation.

        self.app.ExecuteKompasCommand.side_effect = undo
        doc.RebuildDocument.return_value = False
        with patch.object(storage, 'read_record', side_effect=AssertionError('legacy reader')), \
                self.assertRaises(update.UpdateError) as error:
            build_member(h, replace(m, inputs=dict(m.inputs, B=123.)), before)
        self.assertEqual(error.exception.code, 'RECOVERED')
        self.app.ExecuteKompasCommand.assert_called_once()
        self.assertAlmostEqual(capture_member(h, child).measurement.B, 90.)
        self.assertEqual(doc.raw, raw)
        self.assertIsNone(doc.variable)
        self.assertFalse(doc.UndoContainer)
        self.assertFalse(self.owner._editing)
        self.assertFalse(self.owner.recovery_unverified)

    def test_undo_with_wrong_parent_cannot_report_recovery(self):
        m = self.members[0]
        h, child = self.create(m)
        before = capture_member(h, child)
        h.document.RebuildDocument.return_value = False

        def undo(*args):
            h.document.raw = dump(replace(child, parent=str(uuid4())))

        self.app.ExecuteKompasCommand.side_effect = undo
        with self.assertRaises(update.UpdateError) as error:
            build_member(h, replace(m, inputs=dict(m.inputs, B=48.)), before)
        self.assertEqual(error.exception.code, 'RECOVERY_UNVERIFIED')
        self.assertTrue(self.owner.recovery_unverified)
        self.assertFalse(self.app.EnableTaskAccess)

    def test_folded_state_and_empty_template_are_required(self):
        m = self.members[1]
        h, child = self.create(m)
        h.document.part.SheetMetalBendUnfoldParameters.Unfold = True
        with self.assertRaisesRegex(storage.StorageError, 'Сверните'):
            build_member(h, replace(m, inputs=dict(m.inputs, B=49.)), capture_member(h, child))
        self.assertEqual(self.flat.call_count, 2)
        self.assertEqual(read_envelope(h.document), child)
        with self.assertRaises(storage.StorageError):
            build_member(h, m, None)
        self.assertEqual(self.flat.call_count, 2)

    def test_active_input_lease_is_required_before_any_geometry(self):
        from razvertka.kompas_v24.session import SessionError
        m = self.members[0]
        h = self.handle(m)
        self.owner._exclusive = False
        self.app.EnableTaskAccess = True
        with self.assertRaisesRegex(SessionError, 'BUSY'):
            build_member(h, m, None)
        self.assertFalse(h.document.objects)
        self.assertIsNone(h.document.raw)
        self.assertTrue(self.app.EnableTaskAccess)

    def test_changed_id_during_edit_does_not_produce_new_record(self):
        m = self.members[0]
        h, child = self.create(m)
        before = capture_member(h, child)
        original = h.document.geometry
        get_ids = storage.feature_ids

        def other_ids(doc, roles):
            return dict(get_ids(doc, roles), profile='other')

        def undo(*args):
            h.document.objects['id-shell'].geometry = original

        self.app.ExecuteKompasCommand.side_effect = undo
        with patch.object(storage, 'feature_ids', side_effect=other_ids), \
                self.assertRaises(update.UpdateError) as error:
            build_member(h, replace(m, inputs=dict(m.inputs, B=101.)), before)
        self.assertEqual(error.exception.code, 'RECOVERED')
        self.assertEqual(read_envelope(h.document), child)
