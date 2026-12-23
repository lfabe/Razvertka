"""Independent checks for eccentric conical branch ID 215."""
from dataclasses import replace
import math
import unittest


class EccentricTests(unittest.TestCase):
    def setUp(self):
        from razvertka.elements.cone_05.geometry import EccentricCone
        self.p = EccentricCone(bottom=300., top=120., height=300., offset=60.,
                               seam=45., thickness=2., lap=6.)

    def test_outer_circles_and_generators(self):
        p = self.p
        for b, length in [(0, 301.496268634), (45, 306.697321089), (90, 318.904374382),
                          (180, 335.410196625), (270, 318.904374382)]:
            theta = math.radians(b)
            bottom, top = p.point(0, theta), p.point(300, theta)
            self.assertAlmostEqual(math.dist(bottom, (0., 0., 0.)), 150.)
            self.assertAlmostEqual(math.dist(top, (60., 0., 300.)), 60.)
            self.assertAlmostEqual(p.generator(theta), length)
            self.assertAlmostEqual(math.dist(bottom, top), length)
            for i in range(11):
                pt = p.point(30*i, theta)
                self.assertAlmostEqual(math.dist(bottom, pt), i*length/10)
        self.assertAlmostEqual(p.generator(p.b), 306.697321089)
        self.assertAlmostEqual(replace(p, offset=90.).generator(0.), 300.)

    def test_width_in_every_horizontal_section(self):
        for b in (0., 90., 180., 359.9):
            p = replace(self.p, seam=b)
            for i in range(41):
                z = i*7.5
                for f in (0., .5, 1.):
                    x,y,h = p.contact(z,f)
                    self.assertEqual(h,z)
                    r = math.hypot(x-z/5,y)
                    self.assertAlmostEqual(r,150-.3*z)
                    angle = math.remainder(math.atan2(y,x-z/5)-math.radians(b), math.tau)
                    self.assertAlmostEqual(r*angle,6*f)

    def test_inner_diameters_use_both_extreme_generator_angles(self):
        p = self.p
        self.assertAlmostEqual(p.neutral[0],297.876978449)
        self.assertAlmostEqual(p.neutral[1],117.876978449)
        self.assertAlmostEqual(p.inner[0],295.753956898)
        self.assertAlmostEqual(p.inner[1],115.753956898)
        inner = p.from_inner(*p.inner, p.height, p.offset, p.seam, p.thickness, p.lap)
        self.assertAlmostEqual(inner.bottom,300.)
        self.assertAlmostEqual(inner.top,120.)

    def test_zero_offset_agrees_with_type_two(self):
        from geometry import Parameters
        p = replace(self.p, offset=0.)
        q = Parameters.for_cone(300,120,300,2,6)
        self.assertAlmostEqual(p.inner[0], q.bottom-2*q.radial_step())
        self.assertAlmostEqual(p.inner[1], q.top-2*q.radial_step())
        for i in range(13):
            t = math.tau*i/12
            self.assertAlmostEqual(p.generator(t), q.height*q.s)
            self.assertAlmostEqual(p.developed_angle(t), t*q.k/q.s)
        for z in (0.,150.,300.):
            x,y,_ = p.contact(z,1.)
            self.assertAlmostEqual(math.hypot(x,y),q.R(z))

    def test_developed_circles_keep_lengths_and_local_metric(self):
        p = self.p
        for t in (0., .42, 2.3, math.pi, 5.7, math.tau):
            lo, hi = p.flat(0.,t), p.flat(300.,t)
            self.assertAlmostEqual(math.dist(lo,hi),p.generator(t+p.b),places=7)
        # The oblique development must preserve both the tangent lengths
        # and the generally non-right angle between a rim and a generator.
        for z in (0.,150.,300.):
            for t in (.2,1.,2.,4.,6.):
                eps = 1.e-5
                v = tuple((a-b)/(2*eps) for a,b in
                          zip(p.flat(z,t+eps),p.flat(z,t-eps)))
                g = tuple((a-b)/300 for a,b in zip(p.flat(300.,t),p.flat(0.,t)))
                r = 297.876978449/2-.3*z
                self.assertAlmostEqual(math.hypot(*v),r,places=5)
                self.assertAlmostEqual(sum(x*y for x,y in zip(v,g)),
                                       -.2*r*math.sin(t+math.pi/4),places=5)

    def test_invalid_input_is_rejected(self):
        for bad in [dict(bottom=120),dict(height=0),dict(top=0),dict(thickness=0),
                    dict(lap=-1),dict(lap=60),dict(offset=float("inf")),dict(offset=True),
                    dict(seam=360),dict(seam=-1),dict(top=3.)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(self.p,**bad)

    def test_parallel_arc_profiles_have_a_common_tangent_plane_on_each_ruling(self):
        from razvertka.elements.cone_05.profile import profiles
        for x,b in [(0.,0.),(60.,45.),(90.,180.),(-60.,358.)]:
            p = replace(self.p, offset=x, seam=b)
            lo,hi = profiles(p)
            for wire in (lo,hi):
                self.assertEqual(len(wire),4)
                for a,c in zip(wire,wire[1:]):
                    self.assertLess(math.dist(a["end"],c["start"]),1e-8)
                    self.assertLess(abs(math.remainder(a["end_deg"]-c["start_deg"],360)),1e-8)
            for a,c in zip(lo,hi):
                self.assertAlmostEqual(c["center"][0]-a["center"][0],x)
                self.assertAlmostEqual(c["center"][1],a["center"][1])
                self.assertAlmostEqual(a["radius"]-c["radius"],90.)
                self.assertAlmostEqual(a["start_deg"],c["start_deg"])
                self.assertAlmostEqual(a["sweep_deg"],c["sweep_deg"])
            self.assertLess(math.dist(lo[0]["start"],p.contact(0.,0.)[:2]),1e-8)
            self.assertLess(math.dist(hi[0]["start"],p.contact(300.,0.)[:2]),1e-8)

    def test_lip_normal_offset_at_intermediate_heights(self):
        from razvertka.elements.cone_05.profile import profiles
        for x,b in [(0.,0.),(60.,45.),(90.,180.),(-60.,358.)]:
            p = replace(self.p, offset=x, seam=b)
            lo,hi = profiles(p)
            # Independently offset the loft surface by s along its 3D normal.
            # Check the resulting point in the section at its actual height.
            for i in range(41):
                z = 2+296*i/40
                r = 150-.3*z
                for j in range(11):
                    t = math.radians(b)+6*j/(10*r)
                    nx,ny = math.cos(t),math.sin(t)
                    nz = .3-x/300*nx
                    shift = 2/math.sqrt(1+nz*nz)
                    cx,cy = lo[-1]["center"]
                    rr = lo[-1]["radius"]-.3*z
                    xx = cx+z*x/300+(rr-shift)*nx
                    yy = cy+(rr-shift)*ny
                    zz = z-shift*nz
                    gap = math.hypot(xx-zz*x/300,yy)-(150-.3*zz)
                    self.assertGreaterEqual(gap,-1e-9)
                    self.assertLess(gap,.001)

    def test_coaxial_profiles_match_the_original_macro(self):
        from geometry import shell_profile, Parameters
        from razvertka.elements.cone_05.profile import profiles
        p = replace(self.p, offset=0., seam=0.)
        stock = Parameters.for_cone(300.,120.,300.,2.,6.)
        low,_ = profiles(p)
        for old,new in zip(shell_profile(stock),low):
            self.assertLess(math.dist(old["center"],new["center"]),1e-9)
            for key in ("radius","start_deg","sweep_deg"):
                self.assertAlmostEqual(old[key],new[key])

    def test_unsafe_lip_is_rejected_without_reducing_width(self):
        from razvertka.elements.cone_05.profile import profiles
        with self.assertRaises(ValueError):
            profiles(replace(self.p,offset=270.,lap=30.))

    def test_trim_tracks_contact_after_true_normal_offset(self):
        from razvertka.elements.cone_05.profile import lip_circle, landing
        for x,b in [(0.,0.),(60.,45.),(90.,90.),(120.,0.),(-60.,359.)]:
            p = replace(self.p, offset=x, seam=b)
            lip = lip_circle(p)
            for i in range(41):
                z = 7.5*i
                t, h = landing(p,lip,z)
                self.assertTrue(lip.start < t < lip.end)
                # Independently reconstruct the inner point at normal distance s.
                nx,ny = math.cos(t), math.sin(t)
                nz = .3-x/300*nx
                shift = 2/math.sqrt(1+nz*nz)
                xx = lip.center.real+x*h/300+(150+lip.rise-.3*h-shift)*nx
                yy = lip.center.imag+(150+lip.rise-.3*h-shift)*ny
                self.assertAlmostEqual(h-shift*nz,z)
                r = 150-.3*z
                delta = math.remainder(math.atan2(yy,xx-x*z/300)-math.radians(b),math.tau)
                self.assertAlmostEqual(delta*r,6.,places=8)
                self.assertLess(math.dist((xx,yy,z),p.contact(z,1.)),.001)

    def test_measured_profiles_detect_offset_and_inconsistent_seam(self):
        from razvertka.elements.cone_05.profile import profiles, read_sections
        from types import SimpleNamespace as NS
        for x,b in [(0.,0.),(60.,45.),(90.,90.),(-60.,359.)]:
            p = replace(self.p, offset=x, seam=b)
            def read(wire,z):
                return [NS(center=(*arc["center"], z), radius=arc["radius"],
                           length=arc["radius"]*math.radians(arc["sweep_deg"]),
                           ends=tuple((*arc[k],z) for k in ("end","start")))
                        for arc in reversed(wire)]
            lo,hi = profiles(p)
            lower,upper = read(lo,0.),read(hi,300.)
            actual = read_sections(lower,upper)
            for key,v in dict(D=300.,d=120.,X=x,B=b,H=300.).items():
                self.assertAlmostEqual(actual[key],v)
            shifted = read(profiles(replace(p,seam=(b+2)%360))[1],300.)
            with self.assertRaises(ValueError):
                read_sections(lower,shifted)
            upper[-1].center = (x,1.,300.)
            with self.assertRaises(ValueError):
                read_sections(lower,upper)

    def test_trial_requires_the_same_two_distinct_contact_faces_throughout(self):
        from probes.v24.cone_05_trial import check_strip
        class Face:
            def __init__(self, lo, hi):
                self.lo,self.hi = lo,hi

            def GetDistanceToPoint(self,x,y,z):
                return 0. if self.lo <= z <= self.hi else .02

        wall = Face(0,300)
        self.assertEqual(check_strip(self.p,[wall,Face(0,300),Face(-5,0)]),0.)
        for faces in ([wall], [wall,Face(0,149),Face(149,300)], [wall,Face(0,298)]):
            with self.assertRaises(RuntimeError):
                check_strip(self.p,faces)

    def test_neutral_strip_lengths_and_seam_on_type_two(self):
        from razvertka.elements.cone_05.development import develop
        from geometry import Parameters, shell_profile
        p = replace(self.p, offset=0., seam=0.)
        shell = Parameters.for_cone(300.,120.,300.,2.,6.)
        strips, trim = develop(p)
        self.assertEqual(len(strips),4)
        self.assertEqual(len(trim),41)
        for first, second in zip(strips, strips[1:]):
            self.assertEqual(first[-1],second[0])
        for wire,arc in zip(strips, shell_profile(shell)):
            for i in (0,1):
                # A normal offset also moves the end in Z. Its horizontal
                # component is s*cos(alpha)/2, not the fixed-Z radial step.
                r = arc["radius"]-i*90-p.thickness/(2*shell.s)
                beta = math.radians(arc["sweep_deg"])*shell.k/shell.s
                expected = 2*r*shell.s/shell.k*math.sin(beta/2)
                self.assertAlmostEqual(abs(wire[0][i]-wire[-1][i]),expected,places=6)
        start,end = strips[-1][0]
        axis = (end-start)/abs(end-start)
        lip_radius = 150+shell.radial_step()-p.thickness/(2*shell.s)
        apex = start+axis*lip_radius*shell.s/shell.k
        for i,pt in enumerate(trim):
            z = i*7.5
            theta = 6/(150-.3*z)*shell.k/shell.s
            rho = (lip_radius-.3*(z+2*.3/shell.s))*shell.s/shell.k
            self.assertAlmostEqual(abs(pt-apex),rho,places=6)
            self.assertAlmostEqual(abs(pt-(apex-axis*rho*complex(math.cos(theta),-math.sin(theta)))),0.,places=6)

    def test_eccentric_development_preserves_generators_and_converges(self):
        from razvertka.elements.cone_05.development import develop
        from razvertka.elements.cone_05.profile import profiles
        p = self.p
        strips,trim = develop(p)
        finer,other = develop(p, step=math.radians(.25))
        for panel,ref,spec in zip(strips,finer,profiles(p)[0]):
            for i,(a,b) in enumerate(panel):
                theta = math.radians(spec["start_deg"]+spec["sweep_deg"]*i/(len(panel)-1))
                self.assertAlmostEqual(abs(a-b),p.generator(theta),places=7)
            self.assertLess(abs(panel[-1][0]-ref[-1][0]),1e-6)
        self.assertLess(max(abs(a-b) for a,b in zip(trim,other)),1e-6)

    def test_fractional_height_samples_the_exact_top(self):
        from razvertka.elements.cone_05.development import develop
        from probes.v24.cone_05_trial import check_strip
        from types import SimpleNamespace as NS
        p = replace(self.p, height=204.809)
        strips,cut = develop(p)
        self.assertEqual(len(cut),41)
        self.assertEqual(check_strip(p,[NS(GetDistanceToPoint=lambda *pt: 0.) for _ in range(2)]),0.)

    def test_reject_broken_transition_and_invalid_width(self):
        from razvertka.elements.cone_05.profile import profiles, read_sections, SectionArc
        def wire(arcs, z):
            return [SectionArc((*a["center"],z),a["radius"],a["radius"]*math.radians(a["sweep_deg"]),
                               tuple((*a[k],z) for k in ("start","end"))) for a in arcs]
        lo,hi = profiles(self.p)
        broken = wire(hi,300.)
        broken[2] = replace(broken[2],ends=((0.,0.,300.), broken[2].ends[1]))
        with self.assertRaises(ValueError):
            read_sections(wire(lo,0.),broken)
        with self.assertRaises(ValueError):
            self.p.contact(0.,1.01)

    def test_native_sections_and_cut(self):
        from razvertka.elements.cone_05.trim import native_profiles, cut_path
        from razvertka.elements.cone_05.profile import SectionArc, read_sections
        for x in (0.,60.,90.,120.,-60.):
            p = replace(self.p, offset=x)
            wires = native_profiles(p)
            samples = []
            for w,z in zip(wires,(0.,p.height)):
                self.assertEqual(len(w),5)
                for a,b in zip(w,w[1:]):
                    self.assertLess(math.dist(a["end"],b["start"]),1e-8)
                samples.append([SectionArc((*a["center"],z),a["radius"],a["radius"]*math.radians(a["sweep_deg"]),
                                           tuple((*a[k],z) for k in ("start","end"))) for a in w])
            self.assertAlmostEqual(read_sections(*samples)["X"],x)
            points = cut_path(p)
            self.assertEqual(len(points),49)
            self.assertLess(points[0].real,0.)
            self.assertGreater(points[-1].real,p.generator(p.b))
            self.assertTrue(all(a.real<b.real for a,b in zip(points,points[1:])))

    def test_native_record_and_diameter_basis(self):
        from razvertka.elements.cone_05.adapter import Cone5
        from types import SimpleNamespace
        el = Cone5()
        inputs = el.form().inputs
        self.assertEqual(el.prepare(inputs).geometry,self.p)
        d1,d2 = self.p.inner
        params = el.prepare(dict(inputs,D=d1,d=d2,basis="inner",X="60,0"))
        self.assertAlmostEqual(params.geometry.bottom,300.)
        record = SimpleNamespace(input=params.input,seam=params.seam,sheet=params.sheet,
                                 features=el.role_types)
        self.assertEqual(el.unpack(record),params)
        with self.assertRaises(ValueError):
            el.prepare(dict(inputs, X=True))
        with self.assertRaises(ValueError):
            el.prepare(dict(inputs, L=30., X=270.))

    def test_contact_cannot_be_proved_by_endpoints(self):
        from razvertka.elements.cone_05.reader import check_spans
        spans = [[(0,6.,0.),(150.,6.0007,.0005),(300.,6.,0.)]]
        self.assertEqual(check_spans(self.p,spans),6.)
        for bad in [(150.,6.01,0.),(150.,6.,-.002),(150.,float("nan"),0.)]:
            with self.assertRaises(ValueError):
                check_spans(self.p,[[spans[0][0],bad,spans[0][-1]]])
        with self.assertRaises(ValueError):
            check_spans(self.p,[[spans[0][0],spans[0][1]]])

    def test_trim_extends_past_both_outer_rims_on_short_cones(self):
        from razvertka.elements.cone_05.trim import cut_path, angles
        for x,bottom in ((0.,300.),(20.,300.),(50.,200.)):
            p = replace(self.p,height=100.,offset=x,seam=0.,bottom=bottom)
            points = cut_path(p)
            self.assertLess(points[0].real,0.)
            self.assertGreater(points[-1].real,p.generator(angles(p)[0]))

    def test_manual_ruling_is_part_of_snapshot(self):
        from razvertka.elements.cone_05.reader import rulings
        from unittest.mock import Mock
        loft = Mock(EdgesCount=6)
        loft.GetEdgePointParam.side_effect = lambda i,f: (True,1.,2.,3.,float(i),None)
        old = rulings(loft)
        self.assertEqual(loft.GetEdgePointParam.call_count,12)
        loft.GetEdgePointParam.side_effect = lambda i,f: (True,1.,2.,3.,i+(.01 if i==2 and f else 0.),None)
        self.assertNotEqual(old,rulings(loft))
        loft.GetEdgePointParam.side_effect = lambda i,f: (False,0.,0.,0.,0.,None)
        with self.assertRaises(ValueError):
            rulings(loft)

    def test_actual_width_uses_live_panel_split_and_cut(self):
        from razvertka.elements.cone_05.reader import panel_width
        from razvertka.elements.cone_05.trim import native_profiles
        for width in (3., 6., 7.):
            p = replace(self.p, lap=width, seam=359.5)
            w = native_profiles(p)[0]
            split = math.radians(sum(a["sweep_deg"] for a in w[:4]))
            self.assertAlmostEqual(panel_width(p.bottom, split), width)
        with self.assertRaises(ValueError):
            panel_width(300., math.tau)
