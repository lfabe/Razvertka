import math
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from razvertka.elements.cylinder_01.geometry import CylinderGeometry
from razvertka.elements.cylinder_01.model import check_contact
from razvertka.elements.cylinder_01.reader import Measurement, read_arcs
from razvertka.ui.pipe import PipeControls
from razvertka.record import Record, RecordError, encode, decode
from razvertka.catalog import application_catalog


class CylinderTests(unittest.TestCase):
    def test_read_actual_arcs_in_reverse_order(self):
        p = CylinderGeometry(320, 380, 2, 9)
        arcs = [((*arc["center"], 0), arc["radius"], arc["radius"]*math.radians(arc["sweep_deg"]),
                 [(*arc["end"], 0), (*arc["start"], 0)]) for arc in reversed(p.profile())]
        values = dict(s=2, H=380)
        read_arcs(arcs, values, "inner")
        self.assertEqual(values["D"], 316)
        self.assertAlmostEqual(values["L"], 9)
        values = dict(s=2, H=380)
        arcs[1] = ((5, 6, 0), *arcs[1][1:])
        with self.assertRaises(ValueError):
            read_arcs(arcs, values, "outer")
        self.assertEqual(values["D"], 320)
        self.assertNotIn("L", values)

    def test_contact_requires_two_distinct_faces_to_full_height(self):
        p = CylinderGeometry()
        wall = SimpleNamespace(IsCylinder=True, GetDistanceToPoint=lambda x, y, z: 0.)
        lip = SimpleNamespace(IsCylinder=True, GetDistanceToPoint=lambda x, y, z:
                              max(0., 150*math.atan2(y, x)-6))
        check_contact([wall, lip], p)
        with self.assertRaises(RuntimeError):
            check_contact([wall], p)
        original = lip.GetDistanceToPoint
        lip.GetDistanceToPoint = lambda x, y, z: 1 if z == 90 else original(x, y, z)
        with self.assertRaises(RuntimeError):
            check_contact([wall, lip], p)

    def test_form_actual_sizes_and_basis(self):
        element = application_catalog().get("cylinder.01")
        m = Measurement(296, 380, 2, 6, "inner", True, {"H": (400, 380)}, {})
        page = element.form(m)
        self.assertIn("400 → 380", page.notice)
        self.assertEqual(page.profile().diameter, 300)
        self.assertIn("942,908", page.hint(page.profile(), True))
        fields = {"D": Mock()}
        controls = SimpleNamespace(fields=fields, params=page.profile(), editing=True,
                                   inner=Mock(), changed=Mock())
        for inner, expected in ((False, "300"), (True, "296")):
            controls.inner.get.return_value = inner
            PipeControls.switch_basis(controls)
            fields["D"].set.assert_called_with(expected)
        partial = element.form(replace(m, L=None, errors={"L": "Нет контакта"}))
        self.assertFalse(partial.complete)
        self.assertIsNone(partial.inputs["L"])
        self.assertIn("Нет контакта", partial.notice)

    def test_cylinder_record_and_form(self):
        element = application_catalog().get("cylinder.01")
        inputs = element.form().inputs
        self.assertEqual(inputs, dict(basis="outer", D=300, H=400, s=2, L=6))
        p = element.prepare(dict(inputs, basis="inner", D="296", s="2,0"))
        self.assertEqual(p.geometry, CylinderGeometry())
        record = Record(str(uuid4()), p.input, p.seam, p.sheet, {"profile": "A", "shell": "B"},
                        element=element.key)
        self.assertEqual(decode(encode(record)).parameters(), p.geometry)
        for invalid in (replace(record, features={"shell": "A"}),
                        replace(record, input=dict(p.input, d=20)),
                        replace(record, element="cone.02"),
                        replace(record, seam=dict(mode="butt", width=6))):
            with self.assertRaises(RecordError):
                encode(invalid)
        for bad in (dict(inputs, D=False), dict(inputs, s="nan"), dict(inputs, d=80),
                    dict(inputs, basis="middle"), dict(inputs, basis="inner", D=-1)):
            with self.assertRaises(ValueError):
                element.prepare(bad)

    def test_tangent_shell_and_neutral_length(self):
        for diameter, height, thickness, lap in [(300, 400, 2, 6), (100, 175, 1.5, 12),
                                                   (40, 75, 3, 8), (150, 50, 1, 58)]:
            p = CylinderGeometry(diameter, height, thickness, lap)
            arcs = p.profile()
            self.assertEqual(len(arcs), 4)
            for a, b in zip(arcs, arcs[1:]):
                self.assertLess(math.dist(a["end"], b["start"]), 1e-8)
                self.assertAlmostEqual(a["end_deg"], b["start_deg"])
            radius = diameter / 2
            self.assertAlmostEqual(arcs[-1]["radius"] - thickness, radius)
            self.assertAlmostEqual(math.radians(arcs[-1]["sweep_deg"]) * radius, lap)
            developed = sum((a["radius"] - thickness / 2) * math.radians(a["sweep_deg"])
                            for a in arcs)
            self.assertAlmostEqual(developed, p.blank_length)
            self.assertGreater(developed, math.pi * (diameter - thickness) + lap)

    def test_invalid_dimensions(self):
        for key, value in (("diameter", 0), ("height", -1), ("lap", 0), ("thickness", 0),
                           ("lap", 300 * math.pi / 8), ("diameter", 10),
                           ("height", math.nan), ("lap", math.inf), ("thickness", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                replace(CylinderGeometry(), **{key: value})
