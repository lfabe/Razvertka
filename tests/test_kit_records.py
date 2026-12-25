"""Schema 2 ownership, revisions and compatibility with the standalone reader."""
from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from razvertka.composite.model import KitError
from razvertka.composite.records import dump, load, match
from razvertka.kompas_v24 import storage
from razvertka.record import RecordError, decode, encode
from tests.duck_cases import records


class KitRecordsTests(unittest.TestCase):
    def setUp(self):
        self.root, self.kids = records()
        self.left = self.kids['left']
        self.link = self.root.links[0]

    def test_round_trip_and_order(self):
        root = load(dump(self.root))
        self.assertEqual(root, self.root)
        kids = {r: load(dump(c)) for r, c in reversed(self.kids.items())}
        self.assertEqual(kids, self.kids)
        self.assertEqual([len(c.record.features) for c in self.kids.values()], [4, 7, 4])
        self.assertEqual(json.loads(dump(self.left))['record']['schema'], 1)
        match(root, kids)
        match(replace(root, links=tuple(reversed(root.links))), self.kids)

    def test_roles_and_legacy_reader(self):
        with self.assertRaises(RecordError):
            decode(dump(self.left))
        with self.assertRaises(RecordError):
            decode(dump(self.root))
        right = self.kids['right']
        self.assertEqual(self.left.record.input, right.record.input)
        with self.assertRaises(KitError):
            match(self.root, dict(self.kids, left=right, right=self.left))
        with self.assertRaises(KitError):
            match(self.root, dict(self.kids, left=replace(self.left, record=right.record),
                                  right=replace(right, record=self.left.record)))

    def test_legacy_storage_rejects_child_in_base_or_revision(self):
        doc = Mock()
        store = doc.UserDataStoragesMng.Item.return_value.Item.return_value
        record = self.left.record
        standalone = replace(record, revision=2)
        note = SimpleNamespace(Note=encode(standalone), Value=2)
        with patch.object(storage, '_context', return_value=(object(), None)), \
                patch.object(storage, '_revision_variable', return_value=note) as variable:
            store.GetObject.return_value = (storage.KEY, dump(self.left), 0)
            with self.assertRaises(RecordError):
                storage.read_record(doc)
            variable.assert_not_called()
            store.GetObject.return_value = (storage.KEY, encode(record), 0)
            self.assertEqual(storage.read_record(doc), standalone)
            note.Note = dump(replace(self.left, revision=2, record=standalone))
            with self.assertRaises(RecordError):
                storage.read_record(doc)
            store.AddObject.assert_not_called()

    def test_legacy_writer_cannot_replace_envelope_or_create_revision(self):
        doc, part, ids = Mock(ReadOnly=False), Mock(), Mock()
        ids.FindObjectById.side_effect = lambda key, parent: key
        ids.GetObjectId.side_effect = lambda obj, parent: obj
        store = doc.UserDataStoragesMng.Item.return_value.Item.return_value
        store.GetObject.return_value = (storage.KEY, dump(self.left), 0)
        with patch.object(storage, '_context', return_value=(part, ids)), \
                patch.object(storage, '_revision_variable') as revision:
            with self.assertRaises(RecordError):
                storage.write_record(doc, replace(self.left.record, revision=2))
            revision.assert_not_called()
            part.AddVariable.assert_not_called()
            store.AddObject.assert_not_called()
            store.SetObject.assert_not_called()

    def test_snapshots_do_not_share_callers_dictionaries(self):
        original = self.left.record
        inputs = dict(self.root.inputs)
        root = replace(self.root, inputs=inputs)
        child = replace(self.left, record=original)
        before = dump(child)
        inputs['B1'] = 35.
        original.input['B'] = 35.
        original.features['shell'] = 'other'
        self.assertEqual(root.inputs['B1'], 90.)
        self.assertEqual(dump(child), before)
        copy = child.record
        copy.input['B'] = 12.
        self.assertEqual(dump(child), before)
        with self.assertRaises(TypeError):
            root.inputs['B1'] = 15.

    def test_linked_type_must_match_even_if_another_record_is_valid(self):
        other = self.kids['middle'].record
        wrong = replace(other, instance=self.link.instance)
        wrong.validate()
        with self.assertRaises(KitError) as caught:
            match(self.root, dict(self.kids, left=replace(self.left, record=wrong)))
        self.assertEqual(caught.exception.role, 'left')

    def test_common_and_local_revisions(self):
        kids = {r: replace(c, revision=3) for r, c in self.kids.items()}
        middle = kids['middle']
        kids['middle'] = replace(middle, record=replace(middle.record, revision=2))
        links = tuple(replace(l, revision=kids[l.role].record.revision) for l in self.root.links)
        root = replace(self.root, revision=3, links=links)
        match(load(dump(root)), {r: load(dump(c)) for r, c in kids.items()})
        with self.assertRaises(KitError):
            match(root, dict(kids, left=self.left))
        with self.assertRaises(KitError):
            match(root, dict(kids, middle=middle))

    def test_missing_extra_and_wrong_connections(self):
        for kids in ({}, dict(self.kids, other=self.left), dict(self.kids, left=None),
                     dict(self.kids, left=replace(self.left, parent=str(uuid4()))),
                     dict(self.kids, left=replace(self.left, root_file='Соседняя.a3d')),
                     dict(self.kids, left=replace(self.left, role='unknown'))):
            with self.subTest(keys=list(kids)), self.assertRaises(KitError):
                match(self.root, kids)

    def test_bad_versions_and_identifiers(self):
        for obj in (self.root, self.left):
            for data in (dict(schema=1), dict(schema=2.), dict(schema=3),
                         dict(revision=0), dict(revision=True)):
                with self.subTest(data=data), self.assertRaises(KitError):
                    dump(replace(obj, **data))
        for data in (dict(algorithm=True), dict(algorithm=2), dict(key='unknown'),
                     dict(instance='123'), dict(instance=self.link.instance),
                     dict(links=self.root.links[:-1]), dict(inputs={}),
                     dict(inputs=dict(self.root.inputs, B3=360.))):
            with self.subTest(data=data.keys()), self.assertRaises(KitError):
                dump(replace(self.root, **data))
        for data in (dict(parent='123'), dict(parent=self.left.record.instance), dict(role=' ')):
            with self.assertRaises(KitError):
                dump(replace(self.left, **data))

    def test_link_fields_and_pose(self):
        other = self.root.links[-1]
        pose = self.link.pose
        for data in (dict(role=other.role), dict(instance=other.instance), dict(revision=False),
                     dict(file=other.file.upper()), dict(occurrence=other.occurrence),
                     dict(instance='bad'), dict(key='cylinder.03'), dict(role='unknown'),
                     dict(occurrence=''), dict(occurrence='x\0y'), dict(revision=0),
                     dict(pose=replace(pose, z=pose.x)), dict(pose=replace(pose, origin=(0.,))),
                     dict(pose=replace(pose, y=(0., 0., -1.))),
                     dict(pose=replace(pose, x=(float('inf'), 0., 0.)))):
            links = (replace(self.link, **data), *self.root.links[1:])
            with self.subTest(data=data), self.assertRaises(KitError):
                dump(replace(self.root, links=links))

    def test_only_relative_windows_file_names(self):
        for name in ('', '../other', r'..\child', r'C:\file', 'C:relative', 'a/b',
                     'file:stream', 'NUL', 'COM1', 'bad?', 'bad\0name', '.'):
            with self.subTest(name=name), self.assertRaises(KitError):
                dump(replace(self.left, root_file=name+'.a3d'))
            links = (replace(self.link, file=name+'.m3d'), *self.root.links[1:])
            with self.subTest(name=name), self.assertRaises(KitError):
                dump(replace(self.root, links=links))
        with self.assertRaises(KitError):
            dump(replace(self.left, root_file='Утка.m3d'))

    def test_strict_json_and_nested_validation(self):
        raw = dump(self.left)
        old = encode(self.left.record)
        for bad in (None, '', 'null', '[]', '{}', old, raw+'{}', '{"schema":2,'+raw[1:],
                    raw.replace('"features":', '"features":{},"features":'),
                    raw.replace('"record":', '"extra":1,"record":')):
            with self.subTest(raw=str(bad)[:50]), self.assertRaises(KitError):
                load(bad)
        for field, value in [('schema', 2), ('algorithm', 9), ('features', {}), ('element', 'cone.02')]:
            data = json.loads(raw)
            data['record'][field] = value
            with self.subTest(field=field), self.assertRaises(KitError):
                load(json.dumps(data))
            with self.assertRaises(KitError):
                dump(replace(self.left, record=replace(self.left.record, **{field: value})))

    def test_reject_non_finite_and_malformed_fields(self):
        raw = dump(self.root)
        for token in ('NaN', 'Infinity', '-Infinity', '1e999', 'true', '"200"'):
            with self.subTest(token=token), self.assertRaises(KitError):
                load(raw.replace('"D":200.0', '"D":'+token))
        for field, value in [('schema', 3), ('links', {}), ('inputs', []), ('revision', 0)]:
            data = json.loads(raw)
            data[field] = value
            with self.assertRaises(KitError):
                load(json.dumps(data))
        for field, value in [('instance', None), ('pose', {}), ('occurrence', []), ('file', '../x.m3d')]:
            data = json.loads(raw)
            data['links'][0][field] = value
            with self.assertRaises(KitError):
                load(json.dumps(data))
