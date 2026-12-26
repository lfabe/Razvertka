import math
from dataclasses import replace
from types import SimpleNamespace
import unittest
from uuid import uuid4

from razvertka.elements.cylinder_02.geometry import Oblique
from razvertka.elements.cylinder_02.reader import check_depth, read_cut, read_profile
from razvertka.catalog import application_catalog
from razvertka.record import Record, RecordError, encode, decode


class ObliqueTests(unittest.TestCase):
    def test_cut_covers_both_sides_of_the_shell(self):
        cut = SimpleNamespace(Depth=lambda side: 302., ExtrusionType=lambda side: 0)
        check_depth(cut, 152.)
        for side in (True, False):
            with self.assertRaises(ValueError):
                check_depth(SimpleNamespace(Depth=lambda f: 151. if f == side else 302.,
                                            ExtrusionType=cut.ExtrusionType), 152.)
            with self.assertRaises(ValueError):
                check_depth(SimpleNamespace(Depth=cut.Depth, ExtrusionType=lambda f: int(f == side)), 152.)

    def test_measure_rotated_arcs_in_any_order(self):
        for angle in (0, 90, 180, 235.5, 359.99):
            p = Oblique(seam_angle=angle, lap=11)
            arcs = [((*a["center"], 0.), a["radius"], a["radius"]*math.radians(a["sweep_deg"]),
                     [(*a["end"], 0.), (*a["start"], 0.)]) for a in reversed(p.profile())]
            values = dict(H=p.stock, s=2)
            read_profile(arcs, values, "inner")
            self.assertAlmostEqual(values["B"], angle)
            self.assertAlmostEqual(values["L"], 11)
            self.assertAlmostEqual(values["D"], 296)
            with self.assertRaises(ValueError):
                read_profile(arcs[1:], values, "outer")

    def test_measure_cut_from_actual_stock_and_unordered_edges(self):
        p = Oblique(angle=35.5)
        points = [(x, 0., z) for x, z in p.contour()]
        lines = list(zip(points, points[1:]+points[:1]))
        lines = [lines[i][::-1] for i in (2, 0, 3, 1)]
        h, a = read_cut(lines, p.stock-10, 150, 2)
        self.assertAlmostEqual(h, 390)
        self.assertAlmostEqual(a, 35.5)
        for broken in (lines[1:], lines[1:]+lines[1:2], [(points[0], points[2])]+lines[1:]):
            with self.assertRaises(ValueError):
                read_cut(broken, p.stock, 150, 2)
        with self.assertRaises(ValueError):
            read_cut(lines, p.stock, 160, 2)

    def test_subtraction_uses_the_same_oblique_plane_and_must_close_below_the_stock(self):
        for p in (Oblique(38.3,125.09433750952132,2.,6.,7.576520681869295,90.),
                  Oblique(height=1600.,angle=75.)):
            ordinary, waste = p.contour(),p.contour(remove=True)
            self.assertEqual(ordinary[:2],waste[:2])
            self.assertLess(waste[2][1],min(0.,waste[1][1]))
            for contour,remove in ((ordinary,False),(waste,True)):
                points = [(x,0.,z) for x,z in contour]
                lines = [(b,a) for a,b in zip(points,points[1:]+points[:1])]
                args = lines[::-1],p.stock,p.diameter/2,p.thickness
                h,a = read_cut(*args,remove=remove)
                self.assertAlmostEqual(h,p.height)
                self.assertAlmostEqual(a,p.angle)
                with self.assertRaises(ValueError):
                    read_cut(*args,remove=not remove)
            points = [(x,0.,max(z,1.)) for x,z in waste]
            with self.assertRaises(ValueError):
                read_cut(list(zip(points,points[1:]+points[:1])),p.stock,p.diameter/2,p.thickness,
                         remove=True)

    def test_contact_heights_and_rotated_profile(self):
        for angle in (0, 45, 90, 125, 180, 270, 315):
            p = Oblique(seam_angle=angle)
            b = math.radians(angle)
            self.assertAlmostEqual(p.low, 400-300/math.sqrt(3))
            self.assertAlmostEqual(p.ends[0], 400-150*(1-math.cos(b))/math.sqrt(3))
            self.assertAlmostEqual(p.ends[1], 400-150*(1-math.cos(b+6/150))/math.sqrt(3))
            arcs = p.profile()
            for a, c in zip(arcs, arcs[1:]):
                self.assertLess(math.dist(a["end"], c["start"]), 1e-8)
            self.assertAlmostEqual(arcs[0]["start"][0], 150*math.cos(b))
            self.assertAlmostEqual(arcs[-1]["end"][1], 152*math.sin(b+6/150))
            self.assertAlmostEqual(p.blank_length, 942.907960408532)
            self.assertGreater(p.stock, max(p.ends))

    def test_limits(self):
        for key, value in (("angle", 0), ("angle", .00001), ("angle", 90), ("angle", float("nan")),
                           ("seam_angle", -1), ("seam_angle", 360), ("angle", 60),
                           ("height", 120), ("lap", -1), ("angle", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                replace(Oblique(), **{key: value})
        with self.assertRaises(ValueError):
            Oblique(height=301, angle=45, seam_angle=180)
        self.assertAlmostEqual(Oblique(height=301, angle=45, seam_angle=0).low, 1.)

    def test_catalog_form_and_record(self):
        element = application_catalog().get("cylinder.02")
        page = element.form()
        self.assertEqual(page.inputs, dict(basis="outer", D=300, H=400, s=2, L=6, A=30, B=180))
        p = element.prepare(dict(page.inputs, basis="inner", D="296", B="0", A="22,5"))
        self.assertEqual(p.geometry.diameter, 300)
        self.assertAlmostEqual(p.geometry.ends[0], 400)
        record = Record(str(uuid4()), p.input, p.seam, p.sheet,
                        dict(profile="a", shell="b", slopeSketch="c", slopeCut="d"), element=element.key)
        self.assertEqual(decode(encode(record)).parameters(), p.geometry)
        for invalid in (replace(record, features=dict(profile="a", shell="b")),
                        replace(record, input=dict(p.input, B="0")), replace(record, element="cylinder.01")):
            with self.assertRaises(RecordError):
                encode(invalid)
