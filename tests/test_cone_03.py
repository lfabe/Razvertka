"""ID 213. Independent checks of the oblique plane and contact limits."""
import math
import unittest
from dataclasses import replace

from razvertka.elements.cone_03.geometry import ObliqueCone, read_plane


class ObliqueConeTests(unittest.TestCase):
    def test_reference_part_from_native_command_213(self):
        p = ObliqueCone(400, 150, 300, 45, 45, 1, 6)
        r, _, height = p.end(0)
        self.assertAlmostEqual(height, 287.462716-.382683, delta=.000002)
        self.assertAlmostEqual(r, math.hypot(57.337562, 57.337562), delta=.000002)

    def test_section_formula_from_help(self):
        p = ObliqueCone()
        k = math.tan(math.radians(p.angle/2))
        span = p.diameter - (p.high+p.low)*k
        self.assertAlmostEqual(p.slope, (p.high-p.low)/span)
        for z, sign in ((p.low, -1), (p.high, 1)):
            r = p.diameter/2-k*z
            angle = -math.radians(p.seam)
            self.assertAlmostEqual(p.plane(sign*r*math.cos(angle), sign*r*math.sin(angle)), z)
        self.assertGreater(p.shell.height, p.high)
        self.assertAlmostEqual(p.shell.k, k)

    def test_lap_at_actual_cut_not_at_average_height(self):
        for b in (0, 45, 90, 180, 270, 359.9):
            p = ObliqueCone(seam=b)
            for i in range(21):
                f = i/20
                x, y, z = p.end(f)
                self.assertAlmostEqual(p.plane(x, y), z, places=8)
                self.assertAlmostEqual(math.atan2(y,x)*math.hypot(x,y), f*p.lap)
                self.assertTrue(p.low-1e-8 <= z <= p.high+1e-8)
            if b in (0,180):
                self.assertAlmostEqual(p.end(0)[2], p.high if not b else p.low)

    def test_read_reversed_segments_and_modified_plane(self):
        for b in (0, 70, 180, 302):
            p = ObliqueCone(seam=b)
            points = p.contour()
            self.assertLess(max(pt[2] for pt in points[-2:]), 0)
            self.assertLess(points[-1][2], points[0][2])
            lines = list(zip(points, points[1:]+points[:1]))
            for delta in (0, -2):
                moved = [tuple((x,y,z+delta) for x,y,z in edge[::-1]) for edge in lines[::-1]]
                low, high, seam = read_plane(moved, p.shell)
                self.assertAlmostEqual(low, p.low+delta/(1-p.slope*p.shell.k))
                self.assertAlmostEqual(high, p.high+delta/(1+p.slope*p.shell.k))
                self.assertAlmostEqual(seam,b)
            with self.assertRaises(ValueError):
                read_plane(lines[:-1]+lines[:1],p.shell)

    def test_reference_dimensions_and_near_horizontal_case(self):
        # Fixed control values independent of the functions used to draw the UI.
        p = ObliqueCone()
        self.assertAlmostEqual(math.degrees(math.atan(p.slope)), 28.077393, places=6)
        self.assertAlmostEqual(p.end(0)[2], 248.600719, places=6)
        self.assertAlmostEqual(p.end(1)[2], 246.473591, places=6)
        near = replace(p, high=160.01, angle=15., seam=359.9)
        self.assertAlmostEqual(near.end(1)[2], 160.009995, places=6)
        self.assertLess(near.max_rim, near.stock)
        self.assertGreater(near.shell.top, 2*near.step)

    def test_flat_rim_error_uses_observed_polar_angle(self):
        from razvertka.elements.cone_03.geometry import flat_section, rim_error
        for p in (ObliqueCone(), ObliqueCone(diameter=400., angle=50., seam=270.)):
            for theta in (0., 2., 5.5):
                pt = flat_section(p, theta)
                self.assertAlmostEqual(rim_error(p, pt), 0.)
                alpha = math.radians(p.angle/2)
                v = (math.sin(alpha)*math.cos(theta*math.sin(alpha)),
                     math.sin(theta*math.sin(alpha)),
                     -math.cos(alpha)*math.cos(theta*math.sin(alpha)))
                shifted = tuple(x+.023*y for x,y in zip(pt,v))
                self.assertAlmostEqual(rim_error(p, shifted), .023)

    def test_flat_section_is_on_tangent_plane_and_preserves_generators(self):
        from razvertka.elements.cone_03.geometry import flat_section
        p = ObliqueCone()
        alpha = math.radians(p.angle/2)
        sin, cos = math.sin(alpha), math.cos(alpha)
        rho = (p.diameter-p.thickness*cos)/(2*sin)
        center = p.diameter/2-rho*sin, 0., rho*cos
        for b in (0., 45., 180., 295.):
            cone = replace(p, seam=b)
            for i in range(41):
                theta = i*math.pi/24
                x, y, z = flat_section(cone, theta)
                self.assertAlmostEqual((x-p.diameter/2)*cos+z*sin, 0.)
                length = math.dist((x,y,z), center)
                axial = (rho-length)*cos
                r = cone.radius(axial)
                self.assertAlmostEqual(axial, cone.plane(r*math.cos(theta), r*math.sin(theta)))
                self.assertAlmostEqual(y, length*math.sin(theta*sin))
            self.assertAlmostEqual(flat_section(cone, 0.)[2], cone.end(0)[2])

    def test_round_trip_in_trial_catalog_and_stale_snapshot(self):
        from dataclasses import replace
        from uuid import uuid4
        from razvertka.catalog import Catalog
        from razvertka.record import Record, encode, decode
        from razvertka.elements.cone_03.adapter import Cone3
        from razvertka.elements.cone_03.reader import Measurement
        from razvertka.kompas_v24.tree import _role_types
        el, registry = Cone3(), Catalog()
        registry.register(el)
        data = el.form().inputs
        p = el.prepare(data)
        record = Record(str(uuid4()), p.input, p.seam, p.sheet,
                        {k: str(i) for i, k in enumerate(el.role_types)}, element=el.key)
        read = decode(encode(record, catalog=registry), catalog=registry)
        self.assertEqual(_role_types(read), el.role_types)
        self.assertEqual(read.parameters(registry), p.geometry)
        m = Measurement(**data, stock=p.geometry.stock, fingerprint=(1,), errors={}, changes={}, unfolded=False)
        self.assertTrue(el.matches(m, p))
        self.assertFalse(el.same(m, replace(m, H2=m.H2-1)))
        self.assertFalse(el.same(m, replace(m, stock=m.stock+3)))
        self.assertFalse(el.same(m, replace(m, fingerprint=(2,))))
        self.assertFalse(el.same(m, replace(m, B=m.B+.0001)))

    def test_profile_and_trim_edits_invalidate_open_form(self):
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        from razvertka.elements.cone_03 import reader
        from razvertka.elements.cone_02.reader import Shell
        shell = Shell(150., 263., 2., 15.)
        cut = NS(Depth=lambda side: 302.)
        entries = [("profile", (9.,)), ("trimSketch", (20.,)), ("sectionSketch", (30.,))]
        with patch.object(reader, "_fingerprint", side_effect=lambda _: (shell, entries.copy())):
            first = reader.sketch_state(None, cut)
            for i, (role, points) in enumerate(entries):
                entries[i] = (role, (points[0]-1.,))
                self.assertNotEqual(reader.sketch_state(None, cut), first)
                entries[i] = (role, points)
            cut.Depth = lambda side: 302. if side else 310.
            self.assertNotEqual(reader.sketch_state(None, cut), first)

    def test_adapter_and_record(self):
        from types import SimpleNamespace
        from razvertka.elements.cone_03.adapter import Cone3
        el = Cone3()
        data = el.form().inputs
        p = el.prepare(data)
        self.assertEqual(p.geometry, ObliqueCone())
        inner = el.prepare(dict(data, basis="inner", D=data["D"]-2*p.geometry.step))
        self.assertAlmostEqual(inner.geometry.diameter, p.geometry.diameter)
        self.assertEqual(el.prepare(dict(data, A="30,0")).input, p.input)
        rec = SimpleNamespace(input=inner.input, seam=inner.seam, sheet=inner.sheet,
                              features=dict.fromkeys(el.role_types))
        self.assertEqual(el.unpack(rec), inner)
        rec.features.pop("sectionPlane")
        with self.assertRaises(ValueError):
            el.unpack(rec)
        for bad in (dict(A=True), dict(B="nan"), dict(H1=""), dict(basis="unknown")):
            with self.assertRaises(ValueError):
                el.prepare(dict(data, **bad))

    def test_cut_contact_uses_both_true_section_edges(self):
        from types import SimpleNamespace as NS
        from razvertka.elements.cone_03.reader import check_contact
        p = ObliqueCone()
        def face(offset):
            edge = NS(Owner=NS(Reference=42),
                      MathCurve=NS(GetDistanceToPoint=lambda *pt: offset))
            # v24's face-distance reports a few microns of trim error at the
            # boundary even when the 3D edge itself is accurate.
            def distance(x, y, z):
                return .003 if abs(z-p.plane(x,y)) < 1e-6 else 0.
            return NS(GetDistanceToPoint=distance, LimitingEdges=(edge,))
        com = NS(query=lambda obj, name: obj)
        check_contact(com, [face(0.), face(.0005)], p, 42)
        damaged = face(0.)
        damaged.GetDistanceToPoint = lambda x, y, z: .01 if 50 < z < 60 else 0.
        with self.assertRaises(RuntimeError):
            check_contact(com, [damaged, face(0.)], p, 42)
        with self.assertRaises(RuntimeError):
            check_contact(com, [face(.003), face(0.)], p, 42)
        with self.assertRaises(RuntimeError):
            check_contact(com, [face(0.), face(0.)], p, 43)

    def test_contact_measurement_includes_the_endpoint(self):
        from razvertka.elements.cone_03.reader import check_width
        p = ObliqueCone()
        end = p.end(1)[2]
        samples = [(z*end/40, p.lap) for z in range(41)]
        self.assertEqual(check_width(samples, p), p.lap)
        for invalid in (samples[:-1], samples[:20]+[(end/2, 5.5)]+samples[21:], samples[1:]):
            with self.assertRaises(ValueError):
                check_width(invalid, p)

    def test_reject_degenerate_or_too_short(self):
        p = ObliqueCone()
        for kw in (dict(low=p.high), dict(low=.0001), dict(low=-3), dict(angle=0),
                   dict(angle=180), dict(high=1e5), dict(seam=-1), dict(seam=360),
                   dict(lap=200), dict(diameter=5), dict(thickness=0), dict(low=math.nan)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                replace(p, **kw)
