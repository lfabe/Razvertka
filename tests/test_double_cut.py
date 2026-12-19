import math
from dataclasses import replace
import unittest
from contextlib import nullcontext
from types import SimpleNamespace as NS
from uuid import uuid4
from unittest.mock import Mock, patch

from razvertka.catalog import application_catalog
from razvertka.elements.cylinder_03.geometry import DoubleCut
from razvertka.elements.cylinder_03.reader import read_sections
from razvertka.record import Record, RecordError, encode, decode


class DoubleCutTests(unittest.TestCase):
    def test_profile_hint_distinguishes_nominal_minimum(self):
        page = application_catalog().get("cylinder.03").form()
        self.assertIn("на наружном диаметре", page.hint(DoubleCut(), False))

    def test_update_mixed_segment_directions_preserves_each_reference(self):
        from razvertka.elements.cylinder_02 import model
        sketch = NS(GetPointProjectionToXY=lambda x, y, z: (True, x, z))
        com = NS(query=lambda obj, kind: obj)
        for mask in range(16):
            old, new = DoubleCut().contour(False), DoubleCut(angle=25).contour(False)
            lines = []
            for i in range(4):
                a, b = old[i], old[(i+1)%4]
                if mask & (1 << i):
                    a, b = b, a
                lines.append(NS(X1=a[0], Y1=a[2], X2=b[0], Y2=b[2], Update=Mock(return_value=True)))
            geo = NS(LineSegments=NS(Count=4, Item=lambda i: lines[(i+2)%4]))
            with patch.object(model, "edit_sketch", return_value=nullcontext((None, geo))):
                model._contour(com, sketch, new, Mock())
            for i, line in enumerate(lines):
                a, b = new[i], new[(i+1)%4]
                if mask & (1 << i):
                    a, b = b, a
                self.assertEqual((line.X1, line.Y1, line.X2, line.Y2), (a[0], a[2], b[0], b[2]))

    def test_common_shift_is_measured_and_preserved_when_lap_changes(self):
        from razvertka.elements.cylinder_03 import model
        p = DoubleCut()
        def shifted(lower):
            points = [(x, y, z+2.) for x, y, z in p.contour(lower)]
            return list(zip(points, points[1:]+points[:1]))
        h, _, _, _, shift = read_sections(shifted(False), shifted(True), p.stock, 150, 2)
        self.assertAlmostEqual(h, 400)
        self.assertAlmostEqual(shift, 2.)
        element = application_catalog().get("cylinder.03")
        actual = NS(**element.form().inputs, shift=shift)
        self.assertFalse(element.same(actual, NS(**element.form().inputs, shift=0.)))
        context = NS(before=NS(measurement=actual))
        with patch.object(model, "build_trimmed") as run:
            model.build(context, replace(p, lap=10), {})
        modified = run.call_args.args[1]
        self.assertAlmostEqual(modified.margin, p.margin+2.)

    def test_flat_check_requires_both_planes_at_both_edges(self):
        from razvertka.elements.cylinder_03 import model
        p = DoubleCut(rotation=75, seam_angle=45)
        points = [(150-2*i, i*p.blank_length, p.stock-z)
                  for i in (0, 1) for z in p.limits(*p.contact(i))]
        with patch.object(model, "flat_vertices", return_value=points) as vertices:
            model.check_development(None, None, p)
            for i in range(4):
                vertices.return_value = points[:i]+points[i+1:]
                with self.assertRaises(RuntimeError):
                    model.check_development(None, None, p)

    def test_catalog_form_and_links(self):
        element = application_catalog().get("cylinder.03")
        page = element.form()
        self.assertEqual(page.inputs, dict(basis="outer", D=300, H=400, s=2, L=6,
                                          A1=30, A2=15, A3=0, B=180))
        params = element.prepare(dict(page.inputs, basis="inner", D=296, A3="90,5", B=0))
        self.assertEqual(params.geometry, DoubleCut(rotation=90.5, seam_angle=0))
        names = ("profile", "shell", "slopeSketch", "slopeCut", "lowerPlane", "lowerSketch", "lowerCut")
        roles = {k: str(i) for i, k in enumerate(names)}
        record = Record(str(uuid4()), params.input, params.seam, params.sheet, roles, element=element.key)
        self.assertEqual(decode(encode(record)).parameters(), params.geometry)
        for invalid in (replace(record, features=dict(list(roles.items())[:-1])),
                        replace(record, input=dict(params.input, A3="0")),
                        replace(record, element="cylinder.02")):
            with self.assertRaises(RecordError):
                encode(invalid)
        for key in ("A1", "A2", "A3", "B"):
            with self.assertRaises(ValueError):
                element.prepare(dict(page.inputs, **{key: -1}))

    def test_read_reversed_and_unordered_edges_after_manual_changes(self):
        def edges(points):
            return list(zip(points[1:]+points[:1], points))[::-1]
        for rotation in (0, 45, 90, 165.25, 180, 270, 359.99):
            p = DoubleCut(rotation=rotation)
            first, second = (edges(p.contour(side)) for side in (False, True))
            h, a1, a2, a3, shift = read_sections(first, second, p.stock+20, 150, 2)
            self.assertAlmostEqual(shift, 0.)
            self.assertAlmostEqual(h, 400)
            self.assertAlmostEqual(a1, 30)
            self.assertAlmostEqual(a2, 15)
            self.assertAlmostEqual(a3, rotation)
            changed = [((x, y, z-7), (u, v, w-7)) for (x,y,z),(u,v,w) in second]
            self.assertAlmostEqual(read_sections(first, changed, p.stock, 150, 2)[0], 393)
            for damaged in (second[1:], second[:-1]+[second[0]], first):
                with self.assertRaises(ValueError):
                    read_sections(first, damaged, p.stock, 150, 2)

    def test_aligned_planes_and_lap_ends(self):
        p = DoubleCut()
        self.assertAlmostEqual(p.low, 400 - 300*(math.tan(math.pi/6)+math.tan(math.pi/12)))
        self.assertAlmostEqual(p.ends[0], p.low)
        self.assertAlmostEqual(p.ends[1], 400-150*(1+math.cos(.04))*(math.tan(math.pi/6)+math.tan(math.pi/12)))
        self.assertAlmostEqual(p.blank_length, 942.907960408532)
        self.assertAlmostEqual(replace(p, seam_angle=0).ends[0], 400.)

    def test_parallel_sections_and_quarter_turn(self):
        p = DoubleCut(angle=45, lower_angle=45, rotation=180)
        self.assertAlmostEqual(p.low, 100)
        for deg in range(0, 360, 15):
            for length in replace(p, seam_angle=deg).ends:
                self.assertAlmostEqual(length, 100)
        p = replace(p, height=600, rotation=90, seam_angle=90)
        self.assertAlmostEqual(p.low, 300-150*math.sqrt(2))
        self.assertAlmostEqual(p.ends[0], 450)
        self.assertAlmostEqual(p.ends[1], 300 + 150*(math.cos(.04)-math.sin(.04)))

    def test_bounds_and_transition_at_oblique_minimum(self):
        for field in ("angle", "lower_angle", "rotation", "seam_angle"):
            for value in (-.01, float("inf"), False, 360):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    replace(DoubleCut(), **{field: value})
        for field in ("angle", "lower_angle"):
            for value in (0., .00001, 90.):
                with self.assertRaises(ValueError):
                    replace(DoubleCut(), **{field: value})
        p = DoubleCut(height=514, angle=45, lower_angle=45, rotation=90, seam_angle=0)
        self.assertAlmostEqual(p.low, 214-150*math.sqrt(2))
        with self.assertRaisesRegex(ValueError, "нахлёст"):
            replace(p, seam_angle=225)
        with self.assertRaises(ValueError):
            replace(p, height=512)
        with self.assertRaises(ValueError):
            replace(p, lap=math.pi*300/8)
