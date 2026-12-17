import json
import unittest
from uuid import uuid4

from razvertka.record import ROLES, Record, RecordError, decode, encode


def sample():
    return Record(instance=str(uuid4()), input=dict(basis="inner", D=200, d=80, H=80, s=2.4),
                  seam=dict(mode="lap", width=6), sheet=dict(kFactor=0.5),
                  features={role: str(i) for i, role in enumerate(ROLES, 1)})


class RecordTests(unittest.TestCase):
    def test_roundtrip_inner(self):
        c = sample()
        self.assertEqual(decode(encode(c)), c)
        self.assertEqual(c.parameters().bottom, 206)
        self.assertEqual(json.loads(encode(c))["input"]["D"], 200)

    def test_bad_schema(self):
        for field, invalid in [("schema", 2), ("schema", True), ("element", "unknown"),
                               ("revision", 0), ("algorithm", 2), ("instance", "123"),
                               ("input", None), ("extra", True)]:
            with self.subTest(field=field), self.assertRaises(RecordError):
                data = json.loads(encode(sample()))
                data[field] = invalid
                decode(json.dumps(data))

    def test_corrupt_json(self):
        for raw in ("{", "null", "[]", '{"schema":1,"schema":1}', ""):
            with self.assertRaises(RecordError):
                decode(raw)
        raw = encode(sample())
        with self.assertRaises(RecordError):
            decode('{"revision":1,' + raw[1:])

    def test_duplicate_role_ids(self):
        c = sample()
        c.features["shell"] = c.features["profile"]
        with self.assertRaises(RecordError):
            encode(c)

    def test_missing_role(self):
        c = sample()
        del c.features["trimSketch"]
        with self.assertRaises(RecordError):
            encode(c)

    def test_cone_rules(self):
        for group, field, value in [
            ("input", "basis", "mid"), ("input", "s", True), ("input", "D", 70),
            ("input", "d", float("inf")), ("input", "H", float("nan")),
            ("sheet", "kFactor", .6), ("seam", "mode", "butt"), ("seam", "width", -1),
            ("features", "cut", " "), ("features", "cut", None)
        ]:
            c = sample()
            getattr(c, group)[field] = value
            with self.subTest(field=field), self.assertRaises(RecordError):
                encode(c)
