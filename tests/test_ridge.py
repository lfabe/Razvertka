import math
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.elements.cylinder_04.geometry import Ridge
from razvertka.record import Record, RecordError, decode, encode


class RidgeTests(unittest.TestCase):
    def test_short_lap_contacts_same_two_faces_past_transition(self):
        from razvertka.elements.cylinder_02 import model
        p = Ridge(lap=.02)
        def wall(distance):
            return NS(IsCylinder=True, IsPlanar=False, GetDistanceToPoint=distance)
        fixed = NS(IsCylinder=False, IsPlanar=True, GetDistanceToPoint=lambda *args: 0.)
        faces = [wall(lambda *args: 0.), wall(lambda *args: 0.),
                 wall(lambda x,y,z: abs(y)), fixed]
        com = NS(query=lambda part, kind: part)
        with patch.object(model, "model_objects", return_value=faces):
            self.assertIs(model.check_contact(com, None, p), fixed)
            faces[1] = wall(lambda x,y,z: .01 if y > .019 else 0.)
            with self.assertRaises(RuntimeError):
                model.check_contact(com, None, p)

    def test_record_and_edit_form(self):
        from razvertka.elements.cylinder_04.reader import Measurement
        element = application_catalog().get("cylinder.04")
        page = element.form()
        self.assertEqual(page.inputs, dict(basis="outer", D=300, H=400, s=2, L=6, C1=25, C2=35, B=0))
        p = element.prepare(dict(page.inputs, basis="inner", D="296", C1="40,5", B="90"))
        self.assertEqual(p.geometry, Ridge(left=40.5, seam_angle=90))
        links = dict(profile="p", shell="s", ridgeSketch="rs", ridgeCut="rc")
        record = Record(str(uuid4()), p.input, p.seam, p.sheet, links, element=element.key)
        self.assertEqual(decode(encode(record)).parameters(), p.geometry)
        for invalid in (replace(record, features=dict(profile="p", shell="s", slopeSketch="rs", slopeCut="rc")),
                        replace(record, input=dict(p.input, C1="45")), replace(record, element="cylinder.02")):
            with self.assertRaises(RecordError):
                encode(invalid)
        m = Measurement(296, 400, 2, 6, 45, 35, 90, "inner", True, {"C1": (40.5, 45)}, {}, 5)
        self.assertIn("45°", element.form(m).notice)
        self.assertFalse(element.same(m, replace(m, margin=7)))
        self.assertFalse(element.form(replace(m, C2=None)).complete)

    def test_live_contour_recovers_angles_and_margin(self):
        from razvertka.elements.cylinder_04.reader import read_ridge
        p = Ridge(left=40., right=15., margin=8.)
        points = p.contour()
        lines = list(zip(points[1:]+points[:1], points))[::-1]
        lines[1] = lines[1][::-1]
        h, left, right, margin = read_ridge(lines, p.stock-10, 152)
        for actual, expected in zip((h, left, right, margin), (390, 40, 15, 8)):
            self.assertAlmostEqual(actual, expected)
        for broken in (lines[:-1], lines[1:]+lines[1:2],
                       [((x+1, y, z), b) for (x,y,z),b in lines],
                       [((x+1, y, z), (u+1,v,w)) for (x,y,z),(u,v,w) in lines]):
            with self.assertRaises(ValueError):
                read_ridge(broken, p.stock, 152)

    def test_mixed_segment_directions_and_zero_angle(self):
        from razvertka.elements.cylinder_02.model import _ordered_lines
        points = [(x, -z) for x, _, z in Ridge().contour()]
        for left, right in ((25, 35), (0, 35), (25, 0)):
            src = [(x, -z) for x, _, z in Ridge(left=left, right=right).contour()]
            for mask in range(32):
                lines = []
                for i, (a, b) in enumerate(zip(src, src[1:]+src[:1])):
                    if mask & (1 << i):
                        a, b = b, a
                    lines.append(NS(X1=a[0], Y1=a[1], X2=b[0], Y2=b[1], index=i))
                ordered = _ordered_lines(lines[::-1], points)
                self.assertEqual([(e.index, rev) for e, rev in ordered],
                                 [(i, bool(mask & (1 << i))) for i in range(5)])

    def test_flat_checks_each_crest_including_overlap(self):
        from razvertka.elements.cylinder_04 import model
        p = Ridge(seam_angle=89)
        points = [(150-2*i, p.blank_length*i, h) for i, h in enumerate(p.ends)]
        points += [(150-2*i, y, 400) for i in (0, 1) for y in p.crests(i)]
        with patch.object(model, "flat_vertices", return_value=points) as verts:
            model.check_development(None, None, p)
            for i in range(len(points)):
                verts.return_value = points[:i]+points[i+1:]
                with self.assertRaises(RuntimeError):
                    model.check_development(None, None, p)

    def test_sections_meet_at_the_axis(self):
        p = Ridge()
        self.assertAlmostEqual(p.height_at(-150), 400-150*math.tan(math.radians(25)))
        self.assertAlmostEqual(p.height_at(150), 400-150*math.tan(math.radians(35)))
        self.assertEqual(p.height_at(0), 400)
        self.assertAlmostEqual(p.ends[0], p.height_at(150))
        self.assertAlmostEqual(replace(p, seam_angle=180).ends[0], p.height_at(-150))
        self.assertAlmostEqual(p.blank_length, 942.907960408532)
        self.assertEqual(len(p.contour()), 5)
        self.assertAlmostEqual(p.contour()[1][2], p.stock-p.height)

    def test_crest_points_include_lap_and_exact_seam(self):
        for b in (0, 90, 180, 270):
            p = Ridge(seam_angle=b)
            expected = ([149*math.pi/2, 149*3*math.pi/2] if b in (0, 180) else
                        [0., 149*math.pi, p.blank_length-6.04])
            for inner in (False, True):
                actual = p.crests(inner)
                self.assertEqual(len(actual), len(expected))
                for x, y in zip(actual, expected):
                    self.assertAlmostEqual(x, y)
        p = Ridge(seam_angle=89)
        self.assertAlmostEqual(p.crests(False)[0], 149*math.pi/180)
        self.assertAlmostEqual(p.crests(False)[-1], p.blank_length-6.04+151*math.pi/180)
        self.assertLess(p.ends[0], p.height)
        self.assertLess(p.ends[1], p.height)
        self.assertAlmostEqual(p.ends[1], 400-150*math.sin(.04-math.pi/180)*math.tan(math.radians(25)))

    def test_limits_include_raised_lip_on_either_side(self):
        for field in ("left", "right", "seam_angle"):
            for value in (False, -1, math.inf, math.nan, 360):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    replace(Ridge(), **{field: value})
        for bad in (dict(left=90), dict(right=90), dict(left=0, right=0), dict(height=70)):
            with self.assertRaises(ValueError):
                Ridge(**bad)
        for side in (0, 180):
            with self.assertRaisesRegex(ValueError, "нахлёст"):
                Ridge(height=151, left=45, right=45, seam_angle=side)
        self.assertAlmostEqual(Ridge(height=151, left=45, right=45, seam_angle=90).low, 1.)
        self.assertEqual(Ridge(right=0).height_at(150), 400)
