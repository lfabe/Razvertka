import math
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch
from uuid import uuid4

from razvertka.catalog import application_catalog
from razvertka.elements.cylinder_05.geometry import Inclined
from razvertka.record import Record, RecordError, decode, encode


class InclinedTests(unittest.TestCase):
    def test_manual_stock_trim_and_small_angle_invalidate_open_form(self):
        from razvertka.elements.cylinder_05.reader import Measurement
        element = application_catalog().get("cylinder.05")
        p = Inclined(height=2000, inclination=90, upper=85, lower=0)
        m = Measurement(300, 2000, 2, 6, 90, 85, 0, 0, "outer", False, {}, {}, 0,
                        p.stock, 0, (302, 302, -162, 162))
        self.assertTrue(element.same(m, replace(m, C1=85+1e-12)))
        self.assertGreater(abs(p.ends[0]-replace(p, upper=85.0009).ends[0]), .3)
        self.assertFalse(element.same(m, replace(m, C1=85.0009)))
        self.assertFalse(element.same(m, replace(m, stock=p.stock+5)))
        self.assertFalse(element.same(m, replace(m, cut_extents=(302, 302, -163, 162))))
        self.assertAlmostEqual(replace(p, surplus=5, lap=9).stock, p.stock+5)

    def test_flat_checks_all_four_endpoints(self):
        from razvertka.elements.cylinder_05 import model
        p = Inclined(seam_angle=87)
        points = [(150-2*i, i*p.blank_length, p.stock-w)
                  for i in (0, 1) for w in p.limits(p.contact(i)[0])]
        with patch.object(model, "flat_vertices", return_value=points) as vertices:
            model.check_development(None, None, p)
            vertices.assert_called_once_with(None, None, p, p.local)
            for i in range(4):
                vertices.return_value = points[:i]+points[i+1:]
                with self.assertRaises(RuntimeError):
                    model.check_development(None, None, p)

    def test_reject_unrepresentable_stock_before_build(self):
        for changes in (dict(height=1.7e308, inclination=40, upper=0, lower=0),
                        dict(inclination=5e-324, lower=0), dict(lower=74.99999999999999)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Inclined(**changes)

    def test_read_sections(self):
        from razvertka.elements.cylinder_05.reader import read_sections
        for a, c1, c2 in ((75, 35, 10), (60, 15, 5), (35, 0, 0), (90, 0, 5)):
            p = Inclined(inclination=a, upper=c1, lower=c2, shift=3)
            def edges(upper):
                pts = p.contour(upper)
                return list(zip(pts[1:]+pts[:1], pts))[::-1]
            base, top = edges(False), edges(True)
            top[1] = top[1][::-1]
            for actual, target in zip(read_sections(base, top, p.stock, 152, a), (400, c1, c2, 3)):
                self.assertAlmostEqual(actual, target)
            for invalid in (base[:-1], base[1:]+base[1:2]):
                with self.assertRaises(ValueError):
                    read_sections(invalid, top, p.stock, 152, a)
            with self.assertRaises(ValueError):
                read_sections(base, top, p.stock-10, 152, a)

    def test_order_horizontal_and_sloping_edges(self):
        from razvertka.elements.cylinder_02.model import _ordered_lines
        for upper in (False, True):
            for old, new in ((Inclined(), Inclined(upper=0, lower=0)),
                             (Inclined(upper=0, lower=0), Inclined())):
                pts = [(z, -x) for x, _, z in old.contour(upper)]
                target = [(z, -x) for x, _, z in new.contour(upper)]
                lines = [NS(i=i, X1=b[0], Y1=b[1], X2=a[0], Y2=a[1])
                         for i, (a, b) in enumerate(zip(pts, pts[1:]+pts[:1]))]
                self.assertEqual([(e.i, rev) for e, rev in _ordered_lines(lines[::-1], target, True)],
                                 [(i, True) for i in range(4)])

    def test_record_and_edit_form(self):
        from razvertka.elements.cylinder_05.reader import Measurement
        element = application_catalog().get("cylinder.05")
        form = element.form()
        self.assertEqual(form.inputs, dict(basis="outer", D=300, H=400, s=2, L=6, A=75, C1=35, C2=10, B=0))
        p = element.prepare(dict(form.inputs, basis="inner", D="296", A="64,5"))
        self.assertEqual(p.geometry, Inclined(inclination=64.5))
        links = {key: str(i) for i, key in enumerate(element.role_types)}
        record = Record(str(uuid4()), p.input, p.seam, p.sheet, links, element=element.key)
        self.assertEqual(decode(encode(record)).parameters(), p.geometry)
        del links["axisPlane"]
        with self.assertRaises(RecordError):
            encode(replace(record, features=links))
        m = Measurement(296, 400, 2, 6, 70, 35, 10, 0, "inner", True, {"A": (64.5, 70)}, {}, 0,
                        550, 0, ())
        self.assertIn("70°", element.form(m).notice)
        self.assertFalse(element.same(m, replace(m, shift=5)))
        self.assertFalse(element.form(replace(m, A=None)).complete)

    def test_vertical_height_world_angles_and_seam(self):
        p = Inclined()
        axis = 400/math.sin(math.radians(75))
        self.assertAlmostEqual(p.axis_length, axis)
        self.assertAlmostEqual(p.offset, 400/math.tan(math.radians(75)))
        t1, t2 = math.tan(math.radians(20)), math.tan(math.radians(25))
        self.assertAlmostEqual(p.low, axis-150*(t1+t2))
        self.assertAlmostEqual(p.ends[0], p.low)
        self.assertAlmostEqual(p.ends[1], axis-150*math.cos(.04)*(t1+t2))
        self.assertAlmostEqual(replace(p, seam_angle=180).ends[0], axis+150*(t1+t2))
        self.assertAlmostEqual(p.blank_length, 942.907960408532)
        bottom, top = (p.world(0, 0, w) for w in p.limits(0))
        self.assertAlmostEqual(top[2]-bottom[2], 400)
        self.assertAlmostEqual(top[0]-bottom[0], p.offset)
        for i, angle in enumerate((10, -35)):
            left, right = (p.world(x, 0, p.limits(x)[i]) for x in (-150, 150))
            self.assertAlmostEqual(math.degrees(math.atan2(right[2]-left[2], right[0]-left[0])), angle)

    def test_parallel_and_perpendicular_sections(self):
        for a in (30, 60, 75, 90):
            p = Inclined(inclination=a, upper=0, lower=0)
            for x in (-150, 0, 150):
                lo, hi = p.limits(x)
                self.assertAlmostEqual(hi-lo, p.axis_length)
                self.assertAlmostEqual(p.world(x, 0, hi)[2]-p.world(x, 0, lo)[2], 400)
                self.assertAlmostEqual(math.dist(p.local(*p.world(x, 3, hi)), (x, 3, hi)), 0)
            self.assertAlmostEqual(replace(p, upper=90-a, height=800).slopes[0], 0)

    def test_limits(self):
        for field, value in (("inclination", 0), ("inclination", 91), ("upper", 90),
                             ("lower", 75), ("upper", -1), ("seam_angle", 360),
                             ("height", 50), ("lower", True), ("inclination", math.nan)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                replace(Inclined(), **{field: value})
        with self.assertRaisesRegex(ValueError, "нахлёст"):
            Inclined(inclination=90, upper=45, lower=45, height=301)
        p = Inclined(inclination=90, upper=45, lower=45, height=301, seam_angle=180)
        self.assertAlmostEqual(p.low, 1.)
