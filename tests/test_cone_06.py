"""ID 216: outside cuts, reference generator, flat pattern and live dimensions."""
from dataclasses import replace
import math
import unittest


class TiltedTests(unittest.TestCase):
    @staticmethod
    def measured_shell(p):
        from razvertka.elements.cone_02.reader import Shell
        return Shell(p.diameter/2, p.stock, p.thickness, p.angle/2)

    def setUp(self):
        from razvertka.elements.cone_06.geometry import TiltedCone
        self.p = TiltedCone()

    def test_stock_216_command(self):
        # KOMPAS 24.0.7.0, D400 d200 H300 E30 F60 B180 s2.
        p = self.p
        lo, hi = p.boundary(False, 0), p.boundary(True, 0)
        self.assertAlmostEqual(math.dist(lo, hi), 185.428351311, places=6)
        self.assertAlmostEqual(lo[0], 171.428571428, places=6)
        self.assertAlmostEqual(hi[0], 120., places=6)
        z0 = p.rim(False, math.pi)
        self.assertAlmostEqual(lo[2]-z0, 237.538396466, places=6)
        self.assertAlmostEqual(hi[2]-z0, 415.692193817, places=6)
        self.assertAlmostEqual(p.rim(True, math.pi)-z0, 534.46139205, places=6)
        self.assertAlmostEqual(p.radius(z0), 240.)
        self.assertAlmostEqual(p.axial, 346.410161514, places=6)

    def test_two_plane_equations_and_overlap(self):
        for e,f,b in [(30,60,180), (12,42,67), (15,0,270), (15,15,0), (0,20,359.5)]:
            p = replace(self.p, tilt=e, opening=f, seam=b)
            for i in range(41):
                lo, hi = [p.boundary(end,i/40) for end in (False, True)]
                self.assertLess(lo[2],hi[2])
                for (x,y,z),base,slope in [(lo,p.datum,-e),(hi,p.datum+p.axial,f-e)]:
                    r = math.hypot(x,y)
                    self.assertAlmostEqual(math.atan2(y,x)*r,6*i/40)
                    self.assertAlmostEqual(r,200-(z-p.datum)*100/p.axial)
                    self.assertAlmostEqual(z-base,math.tan(math.radians(slope))*r*
                                           math.cos(math.radians(b)+math.atan2(y,x)))
                    self.assertTrue(0<z<p.stock)

    def test_flat_preserves_generators_on_asymmetric_cuts(self):
        p = replace(self.p, tilt=12., opening=47., seam=35.)
        for i in range(101):
            a = 5.5*i/100
            lo,hi = [p.rim(top,a) for top in (False,True)]
            dist = math.hypot(hi-lo,p.radius(lo)-p.radius(hi))
            self.assertAlmostEqual(math.dist(p.flat(False,a),p.flat(True,a)),dist)
            for top in (False,True):
                self.assertAlmostEqual(p.deviation(top, p.flat(top,a)), 0.)
                self.assertAlmostEqual(p.deviation(not top, p.flat(top,a)), dist)

    def test_edit_basis_preserves_both_axis_diameters(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from razvertka.elements.cone_06.adapter import Cone6
        from razvertka.ui.pipe import PipeControls
        el = Cone6()
        values = el.form().inputs
        form = el.form(SimpleNamespace(**values, complete=True, errors={}, changes={"E":(25.,30.)}))
        self.assertIn("30°", form.notice)
        fields = {key: Mock() for key in ("D", "d")}
        controls = SimpleNamespace(params=form.profile(), fields=fields, editing=True,
                                   inner=SimpleNamespace(get=lambda: True), changed=Mock())
        PipeControls.switch_basis(controls)
        values.update({key: field.set.call_args.args[0] for key,field in fields.items()})
        result = form.parse([values[key] for key in el.dimensions], inner=True)
        self.assertAlmostEqual(result.bottom, self.p.bottom)
        self.assertAlmostEqual(result.top, self.p.top)
        self.assertIn("185,428", form.hint(result, True))

    def test_actual_sketch_independent_of_order_and_direction(self):
        from razvertka.elements.cone_06.geometry import read_planes
        for b in (0., 90., 180., 315.):
            p = replace(self.p, seam=b, tilt=15., opening=35.)
            def sketch(upper):
                pts = [(x,y,z-(2 if upper and i<2 else 0))
                       for i,(x,y,z) in enumerate(p.contour(upper))]
                return list(zip(pts,pts[1:]+pts[:1]))
            lower, lines = sketch(False), sketch(True)
            shell = self.measured_shell(p)
            v = read_planes(lower, [pair[::-1] for pair in reversed(lines)], shell, b)
            self.assertAlmostEqual(v["D"],400.)
            self.assertAlmostEqual(v["d"],200.+4*p.k)
            self.assertAlmostEqual(v["E"],15.)
            self.assertAlmostEqual(v["F"],35.)
            self.assertAlmostEqual(v["H"],300.-2*math.cos(math.radians(15)))
            for bad in (lines[:-1],lines[:-1]+lines[:1]):
                with self.assertRaises(ValueError):
                    read_planes(lower,bad,shell,b)
            with self.assertRaises(ValueError):
                read_planes(lower,lines,shell,b+1)
            with self.assertRaises(ValueError):
                read_planes(lines,lower,shell,b)

    def test_recover_changed_small_diameter_without_using_old_lap(self):
        from razvertka.elements.cone_06.geometry import read_planes
        old = replace(self.p, lap=45.)
        current = replace(old, top=120., lap=6.)
        # The old overlap cannot fit this stock. Read the live dimensions first.
        with self.assertRaises(ValueError):
            replace(current, lap=old.lap)

        def lines(upper):
            pts = current.contour(upper)
            return list(zip(pts, pts[1:]+pts[:1]))

        values = read_planes(lines(False), lines(True), self.measured_shell(current), current.seam)
        self.assertAlmostEqual(values["d"], 120.)
        self.assertAlmostEqual(values["H"], 300.)

    def test_separate_cuts_share_plane_and_keep_opposite_stock_end(self):
        from razvertka.elements.cone_06.adapter import Cone6
        from razvertka.kompas_v24.tree import _role_types
        from types import SimpleNamespace
        roles = Cone6.role_types
        self.assertEqual(len(roles), 11)
        self.assertEqual(_role_types(SimpleNamespace(features=roles)), roles)
        for b in (0., 67., 90., 180., 270.):
            p = replace(self.p, seam=b)
            self.assertTrue(all(z < 0 for x,y,z in p.contour(True)[2:]))
            self.assertTrue(all(z > p.stock for x,y,z in p.contour(False)[:2]))

    def test_reject_crossing_planes_or_unbounded_sections(self):
        for changes in [dict(bottom=200.),dict(top=0.),dict(height=50.),dict(tilt=-1),
                        dict(tilt=90),dict(opening=120),dict(opening=-10),dict(seam=360),
                        dict(thickness=True),dict(height=math.inf),dict(lap=0),dict(extra=-4)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.p,**changes)

    def test_closing_line_clears_steep_rim_outside_the_stock(self):
        p = replace(self.p, bottom=509., height=220., tilt=35., opening=19., seam=4.)
        for upper in (False, True):
            a,b,c,d = p.contour(upper)
            self.assertGreater(min(a[2]-d[2], b[2]-c[2]), 0.)

    def test_record_inner_basis_and_seam(self):
        from razvertka.elements.cone_06.adapter import Cone6
        from razvertka.catalog import Catalog
        from razvertka.record import Record, encode, decode
        from uuid import uuid4
        el,reg = Cone6(),Catalog()
        reg.register(el)
        data = el.form().inputs
        self.assertEqual(el.prepare(data).geometry,self.p)
        shift = 4*math.hypot(1.,100/346.41016151377545)
        params = el.prepare(dict(data,D=400-shift,d=200-shift,basis="inner",B="12,5"))
        self.assertAlmostEqual(params.geometry.bottom,400.)
        self.assertAlmostEqual(params.geometry.top,200.)
        self.assertAlmostEqual(params.geometry.seam,12.5)
        record = Record(str(uuid4()),params.input,params.seam,params.sheet,
                        {k:str(i) for i,k in enumerate(el.role_types)},element=el.key)
        self.assertEqual(el.unpack(decode(encode(record,catalog=reg),catalog=reg)),params)
        for bad in (dict(B=True),dict(E=90.),dict(d=-1),dict(F="nan")):
            with self.assertRaises(ValueError):
                el.prepare(dict(data,**bad))

    def test_width_must_reach_both_rims(self):
        from razvertka.elements.cone_06.reader import check_width
        p = self.p
        a, b = (p.boundary(top,1.)[2] for top in (False,True))
        points = [(a,6.),((a+b)/2,6.),(b,6.)]
        self.assertEqual(check_width(points,p),6.)
        for bad in (points[1:],points[:-1],[(a,6.),((a+b)/2,6.002),(b,6.)]):
            with self.assertRaises(ValueError):
                check_width(bad,p)

    def test_reordered_tilted_cut_edges(self):
        from types import SimpleNamespace
        from razvertka.elements.cylinder_02.model import _ordered_lines
        pts = [(-10,11),(10,16),(10,-4),(-10,3)]
        lines = [SimpleNamespace(X1=c,Y1=d,X2=a,Y2=b)
                 for (a,b),(c,d) in zip(pts,pts[1:]+pts[:1])]
        got = list(_ordered_lines(lines[::-1],pts,True))
        self.assertEqual(got,[(line,True) for line in lines])
