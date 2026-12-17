from math import atan2, degrees, dist, hypot, isclose, pi, radians
import unittest
from geometry import (Parameters, analytic_trim, audit, biarc_flat_trim,
                      build_profiles, support, transition_point, shell_profile, flat_lap_curves)
from cone_dialog import parse_dimensions


def evaluate_rational_bezier(points, weights, t):
    poles=[(x*w,y*w,w) for (x,y),w in zip(points,weights)]
    while len(poles)>1:
        poles=[tuple((1-t)*x+t*y for x,y in zip(a,b)) for a,b in zip(poles,poles[1:])]
    x,y,w=poles[0]
    return x/w,y/w


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.p=Parameters()
        self.ref=build_profiles(self.p)["sections"]

    def test_drafted_shell_tangency_and_lap(self):
        p = self.p
        for gap in (0., .2):
            arcs = shell_profile(p, gap)
            self.assertEqual(len(arcs), 4)
            for a, b in zip(arcs, arcs[1:]):
                self.assertLess(dist(a["end"], b["start"]), 1e-9)
                self.assertAlmostEqual(a["end_deg"], b["start_deg"])
            for z in (0., 200., 400.):
                self.assertGreater(min(a["radius"] for a in arcs)-p.k*z, p.radial_step())
                r = arcs[-1]["radius"] - p.k*z
                self.assertAlmostEqual((r-p.R(z))/p.s-p.thickness, gap)
            self.assertAlmostEqual(arcs[-1]["sweep_deg"], 9.)

    def test_cut_on_developed_lip_maps_to_six_mm(self):
        p = self.p
        b = p.k/p.s
        small = (p.R(p.height)+p.thickness/(2*p.s))/b
        previous = None
        for poles, weights in flat_lap_curves(p, small):
            self.assertTrue(all(w > 0 for w in weights))
            if previous is not None:
                self.assertLess(abs(previous-poles[0]), 1e-9)
            else:
                self.assertLess(abs(poles[0]), small)
            previous = poles[-1]
            xy = [(v.real, v.imag) for v in poles]
            for i in range(201):
                x, y = evaluate_rational_bezier(xy, weights, i/200)
                r = p.R(p.height) + (hypot(x,y)-small)*b
                self.assertAlmostEqual(r*atan2(y,x)/b, 6., places=8)
        self.assertGreater(abs(previous), small + p.height*p.s)

    def test_dimension_entry_and_validation(self):
        self.assertEqual(parse_dimensions("300 80 400 2 6".split()), self.p)
        p = parse_dimensions("500 120 600 1,5 12.5".split())
        self.assertEqual((p.bottom,p.top,p.height,p.thickness,p.lap), (500,120,600,1.5,12.5))
        self.assertGreater(radians(p.lead_degrees)*p.top/2, p.lap)
        for values in ("80 80 200 1 5", "80 300 200 1 5", "100 50 0 1 5",
                       "300 80 400 2 -6", "300 80 400 nan 6", "300 80 400 2 inf",
                       "300 80 400 2 32", "300 80 400 2", "300 80 400 x 6"):
            with self.subTest(values=values), self.assertRaises(ValueError):
                parse_dimensions(values.split())

    def test_inner_diameters_at_both_end_planes(self):
        # A 3:4 slope gives a radial offset of 1.25 times the thickness.
        values = "200 80 80 2,4 6".split()
        outer = parse_dimensions(values)
        inner = parse_dimensions(values, inner=True)
        self.assertEqual(outer, Parameters.for_cone(200, 80, 80, 2.4, 6))
        self.assertEqual(inner, Parameters.for_cone(206, 86, 80, 2.4, 6))
        for z, diameter in [(0, 200), (inner.height, 80)]:
            self.assertAlmostEqual(2*(inner.R(z)-inner.radial_step()), diameter)

    def test_inner_lap_limit_uses_contact_diameter(self):
        values = "300 80 400 2 32".split()
        with self.assertRaises(ValueError):
            parse_dimensions(values)
        p = parse_dimensions(values, inner=True)
        self.assertGreater(radians(p.lead_degrees)*p.top/2, p.lap)
        for values in ("80 80 400 2 6", "300 80 400 2 34", "300 80 400 15 6"):
            with self.subTest(values=values), self.assertRaises(ValueError):
                parse_dimensions(values.split(), inner=True)

    def test_constant_lap_for_different_cones(self):
        for dims in [(500,120,600,1.5,12), (180,60,200,1,10), (320,200,80,2,20),
                     (200,40,180,2.5,10), (300,80,400,2,15), (150,120,10,1,5)]:
            p = Parameters.for_cone(*dims)
            b = p.k / p.s
            small = (p.top/2+p.thickness/(2*p.s))/b
            self.assertEqual(len(shell_profile(p)),4)
            for poles, weights in flat_lap_curves(p, small):
                xy = [(v.real, v.imag) for v in poles]
                self.assertTrue(all(w > 0 for w in weights))
                self.assertGreater(abs(poles[-1]),abs(poles[0]))
                for i in range(41):
                    x,y = evaluate_rational_bezier(xy,weights,i/40)
                    r = p.top/2 + (hypot(x,y)-small)*b
                    self.assertAlmostEqual(r*atan2(y,x)/b,p.lap,places=6)
            self.assertGreater(abs(poles[-1]), small+p.height*p.s+p.thickness*p.k)

    def test_exact_ramp_flats_and_basis_match(self):
        for i in range(1001):
            u=i/1000
            for z,profile in [(0.,self.ref[0]),(self.p.height,self.ref[1])]:
                seg=profile["segments"][3]
                self.assertLess(dist(evaluate_rational_bezier(seg["points"],seg["weights"],u),
                                     transition_point(self.p,z,u)),1e-9)

    def test_coordinates_and_gapped_sheet_start(self):
        for mode in ("exact-pretrim","skew-trial"):
            for appr in ("nurbs","biarcs"):
                sec=build_profiles(self.p,mode=mode,approximation=appr)["sections"]
                for s in sec:
                    a=s["segments"]
                    for x,y in zip(a,a[1:]):
                        self.assertLess(dist(x["end"],y["start"]),1e-8)
                    self.assertGreater(dist(a[0]["start"],a[-1]["end"]),2.)
                    self.assertAlmostEqual(a[0]["start"][0],self.p.R(s["z"]))

    def test_convexity_and_polar_progress(self):
        # Exact normal-angle support and signed angular progression over all stations.
        for clearance in (0.,.2):
            for z in (0.,200.,400.):
                prev=-pi
                for i in range(1001):
                    u=i*.001
                    a,h,_,hpp=support(self.p,u,clearance)
                    self.assertGreater(self.p.R(z) - self.p.radial_step() + h + hpp,12.)
                    b=atan2(*reversed(transition_point(self.p,z,u,clearance)))
                    self.assertGreater(b,prev)
                    prev=b

    def test_matching_biarc_centers_conic_faces(self):
        sec=build_profiles(self.p,approximation="biarcs")["sections"]
        for x,y in zip(sec[0]["segments"],sec[1]["segments"]):
            self.assertLess(dist(x["center"],y["center"]),2e-8)
            self.assertAlmostEqual(x["radius"]-y["radius"],110.,places=7)
            self.assertAlmostEqual(x["sweep_deg"],y["sweep_deg"],places=8)

    def test_trim_exact_width_in_every_plane(self):
        for i in range(1001):
            z=i/1000*self.p.height;r=self.p.R(z)
            x,y,_=analytic_trim(self.p,z)
            self.assertAlmostEqual(hypot(x,y),r,places=10)
            self.assertAlmostEqual(r*atan2(y,x),6,places=10)
            x2,y2,_=analytic_trim(self.p,z,1.)
            self.assertAlmostEqual((hypot(x2,y2)-hypot(x,y))/self.p.s,2,places=10)
            self.assertAlmostEqual(r*atan2(y2,x2),6,places=10)

    def test_biarc_flat_cut_angle(self):
        f=biarc_flat_trim(self.p)
        b=self.p.k/self.p.s
        C=f["landing_center_mm"]
        for z,end,goal in zip(f["z_mm"],f["pretrim_xy_mm"],f["trim_xy_mm"]):
            # The two points are on the same shifted developed circle at each z.
            def h(pt):return hypot(pt[0]-C[0],pt[1]-C[1])
            self.assertAlmostEqual(h(end),h(goal))
            a=lambda q: atan2(q[1]-C[1],q[0]-C[0])
            self.assertAlmostEqual((a(end)-a(goal))/b,radians(9)-6/self.p.R(z))

    def test_landing_oracles_distinguish_failure(self):
        m=audit(self.p,mode="exact-pretrim")
        self.assertAlmostEqual(m["projected_width_mm_bottom_top"][0],23.5619449)
        self.assertAlmostEqual(m["projected_width_mm_bottom_top"][1],6.283185307)
        self.assertLess(abs(m["signed_normal_gap_min_at_z_u_mm"][2]),1e-10)
        m=audit(self.p,mode="skew-trial")
        self.assertGreater(m["width_max_at_z_mm"][1],6.06)
        self.assertLess(m["signed_normal_gap_min_at_z_u_mm"][2],-.104)
        m=audit(self.p,mode="skew-trial",clearance=.2)
        self.assertGreater(m["signed_normal_gap_min_at_z_u_mm"][2],.095)
        self.assertGreater(m["width_max_at_z_mm"][1],6.07)

    def test_invalid_params(self):
        for kwargs in [dict(top=300),dict(top=6),dict(thickness=41),
                       dict(height=0),dict(lap=7),dict(q=.02)]:
            with self.assertRaises(ValueError):Parameters(**kwargs)


if __name__ == "__main__":
    unittest.main()
