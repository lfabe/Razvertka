"""Conical branch 214. Independent section, seam and developed-edge checks."""
from dataclasses import replace
import math
import unittest

from razvertka.elements.cone_03.geometry import flat_section, rim_error


class RidgeConeTests(unittest.TestCase):
    def setUp(self):
        from razvertka.elements.cone_04.geometry import RidgeCone
        self.p = RidgeCone()

    def test_stock_command_214_outer_seam_and_crest(self):
        # KOMPAS v24.0.7.0, outside edge relative to its raised base.
        p = replace(self.p, diameter=400., height=300., angle=45., thickness=1.)
        r, _, z = p.end(0)
        self.assertAlmostEqual(r, math.hypot(67.3700467, 67.3700467), delta=1e-6)
        self.assertAlmostEqual(z, 253.2096689-.3826834, delta=1e-6)
        self.assertAlmostEqual(p.radius(p.height), 75.7359313, delta=1e-6)

    def test_two_slopes_in_the_axial_section(self):
        for b, z in [(0, 190.7591001), (90, 260), (180, 217.1911864), (270, 260)]:
            p = replace(self.p, seam=b)
            self.assertAlmostEqual(p.end(0)[2], z, places=6)
            self.assertAlmostEqual(p.shell.k, math.tan(math.radians(15)))
            self.assertGreater(p.stock, 260)

    def test_lap_straddling_the_crest(self):
        for b in (88., 268.):
            p = replace(self.p, seam=b)
            # Angular distance to the crest is two degrees on the circle at H.
            f = math.radians(2)*(150-260*math.tan(math.radians(15)))/6
            self.assertAlmostEqual(p.end(f)[2], 260)
            self.assertLess(max(p.end(0)[2], p.end(1)[2]), 260)
            for i in range(41):
                x,y,z = p.end(i/40)
                r = 150-z*math.tan(math.radians(15))
                self.assertAlmostEqual(math.hypot(x,y), r)
                self.assertAlmostEqual(math.atan2(y,x)*r, i*.15)
                u = r*math.cos(math.radians(b)+i*.15/r)
                c = 25 if u < 0 else 35
                self.assertAlmostEqual(z+abs(u)*math.tan(math.radians(c)), 260)

    def test_flat_edges_and_crest_stations(self):
        p = replace(self.p, seam=45)
        self.assertEqual(len(p.crest_angles()), 2)
        for t, h in [(0., p.end(0)[2]), (math.pi/4,260), (3*math.pi/4,217.1911864),
                     (5*math.pi/4,260), (7*math.pi/4,190.7591001)]:
            x,y,z = flat_section(p, t)
            sin, cos = math.sin(math.pi/12), math.cos(math.pi/12)
            r = (150-cos)/sin
            self.assertAlmostEqual((r-math.dist((x,y,z),(150-r*sin,0,r*cos)))*cos,h,places=6)
            self.assertAlmostEqual(rim_error(p,(x,y,z)),0.)
        for t in p.crest_angles():
            self.assertAlmostEqual(math.cos(t+math.pi/4),0.)
        self.assertEqual(len(replace(p,seam=100).crest_angles()),1)

    def test_reversed_sketch_and_manual_height_change(self):
        from razvertka.elements.cone_04.geometry import read_section
        for b in (0, 35, 180, 310):
            p = replace(self.p, seam=b, left=0)
            points = [(x,y,z-2) for x,y,z in reversed(p.contour())]
            lines = list(zip(points, points[1:]+points[:1]))
            h, left, right = read_section(lines, p.shell, b)
            self.assertAlmostEqual(h,258)
            self.assertAlmostEqual(left,0)
            self.assertAlmostEqual(right,35)
            with self.assertRaises(ValueError):
                read_section(lines[:-1]+lines[:1], p.shell,b)
            with self.assertRaises(ValueError):
                read_section(lines, p.shell,b+15)

    def test_invalid_ridge_points_to_the_pipe_axis_and_rotated_sketch(self):
        from razvertka.elements.cone_04.geometry import read_section
        p = self.p
        points = p.contour()
        dx, dy = p.direction
        points[1] = (dx, dy, p.height)
        lines = list(zip(points, points[1:]+points[:1]))
        with self.assertRaisesRegex(ValueError, "ось патрубка"):
            read_section(lines, p.shell, p.seam)
        with self.assertRaisesRegex(ValueError, "плоскости эскиза"):
            read_section(lines, p.shell, p.seam + 5)

    def test_reject_before_creating_stock(self):
        for values in [dict(height=105.5), dict(left=90), dict(left=-1), dict(right=0,left=0),
                       dict(height=560), dict(angle=0), dict(angle=180), dict(lap=90),
                       dict(extra=-2), dict(left=math.nan), dict(seam=360), dict(right=True)]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                replace(self.p, **values)


    def test_edit_record_roundtrip_and_actual_dimensions(self):
        from uuid import uuid4
        from razvertka.catalog import Catalog
        from razvertka.record import Record, encode, decode
        from razvertka.elements.cone_04.adapter import Cone4
        from razvertka.elements.cone_04.reader import Measurement
        from razvertka.kompas_v24.tree import _role_types
        el, registry = Cone4(), Catalog()
        registry.register(el)
        data = el.form().inputs
        self.assertEqual(el.prepare(data).geometry, self.p)
        params = el.prepare(dict(data, D=300-4/math.cos(math.pi/12), basis="inner", C1="23,5"))
        self.assertAlmostEqual(params.geometry.diameter,300.)
        self.assertAlmostEqual(params.geometry.left,23.5)
        record = Record(str(uuid4()), params.input, params.seam, params.sheet,
                        {k: str(i) for i,k in enumerate(el.role_types)}, element=el.key)
        read = decode(encode(record, catalog=registry), catalog=registry)
        self.assertEqual(_role_types(read), el.role_types)
        self.assertEqual(read.parameters(registry),params.geometry)
        m = Measurement(**dict(params.input,L=6.), stock=262., fingerprint=(1,),
                        errors={},changes={},unfolded=False)
        self.assertTrue(m.complete and el.matches(m, params))
        for change in (dict(H=255),dict(C1=28),dict(C2=35.0001),dict(B=88),
                       dict(stock=263),dict(fingerprint=(2,))):
            self.assertFalse(el.same(m,replace(m,**change)))
        self.assertFalse(el.matches(replace(m,C2=35.0001),params))
        self.assertFalse(replace(m,errors={"model":"cut"}).complete)
        page = el.form(replace(m,H=255,changes={"H":(260,255)}))
        self.assertEqual(page.profile().height,255)
        self.assertIn("255",page.notice)
        self.assertEqual(page.parse([data[k] for _,_,k in page.fields],inner=False),self.p)
        for bad in (dict(C1=""), dict(C2=True), dict(H=-1), dict(A=180), dict(basis="x")):
            with self.assertRaises(ValueError):
                el.prepare(dict(data, **bad))

    def test_measure_rotated_section_from_plane_and_edges(self):
        from razvertka.elements.cone_04.reader import read_dimensions
        for seam in (0., 45., 180., 311.):
            p = replace(self.p,seam=seam)
            points = [(x,y,z-1) for x,y,z in p.contour()]
            lines = list(zip(points,points[1:]+points[:1]))
            values = read_dimensions(lines, p.shell, (-seam)%360, True)
            self.assertAlmostEqual(values["H"],259)
            self.assertAlmostEqual(values["C1"],25)
            self.assertAlmostEqual(values["C2"],35)
            self.assertAlmostEqual(values["B"],seam)
            with self.assertRaises(ValueError):
                read_dimensions(lines, p.shell,(-seam)%360,False)

    def test_each_cut_face_has_its_own_normal(self):
        p = self.p
        for t, sign in zip(p.slopes, (-1,1)):
            dx,dy = p.direction
            pt = (sign*dx*100,sign*dy*100,260-100*t)
            n = (sign*t*dx,sign*t*dy,1)
            self.assertEqual(p.face_side(pt,n),sign)
            self.assertEqual(p.face_side(pt,tuple(-v for v in n)),sign)
            with self.assertRaises(ValueError):
                p.face_side(pt,(0,0,1))
            with self.assertRaises(ValueError):
                p.face_side((*pt[:2],pt[2]+1),n)


    def test_joint_between_samples_and_both_flat_boundaries(self):
        from razvertka.elements.cone_03.geometry import flat_base
        p = replace(self.p,seam=88.)
        f, = p.contact_joints()
        self.assertAlmostEqual(p.end(f)[2],260.)
        self.assertEqual(self.p.contact_joints(),())
        for t in (0., math.pi/2, math.pi, 5.2):
            low = flat_base(p,t)
            high = flat_section(p,t)
            self.assertAlmostEqual(math.dist(low,high),
                                   p.rim_height(t)/math.cos(math.radians(15)))
        self.assertEqual(flat_base(p,0.),(150.,0.,0.))

    def test_missing_half_or_missing_crest_rejected(self):
        from razvertka.elements.cone_03.model import check_section_faces, check_flat_stations
        p = self.p
        sides = []
        for t, sign in zip(p.slopes, (-1,1)):
            dx,dy = p.direction
            sides.append(((sign*dx*100,sign*dy*100,260-100*t), (sign*t*dx,sign*t*dy,1)))
        check_section_faces(p,sides)
        with self.assertRaises(RuntimeError):
            check_section_faces(p,sides[:1])
        crest = flat_section(p,math.pi/4)
        with self.assertRaises(RuntimeError):
            check_flat_stations(p,lambda pt: math.dist(pt,crest) > .0001,lambda pt: True)
        with self.assertRaises(RuntimeError):
            check_flat_stations(p,lambda pt: True,lambda pt: False)


    def test_record_decodes_without_a_trial_catalog(self):
        from uuid import uuid4
        from razvertka.catalog import application_catalog
        from razvertka.record import Record, encode, decode
        el = application_catalog().get("cone.04")
        params = el.prepare(el.form().inputs)
        record = Record(str(uuid4()), params.input, params.seam, params.sheet,
                        {key: str(i) for i,key in enumerate(el.role_types)}, element=el.key)
        self.assertEqual(decode(encode(record)).parameters(), self.p)

    def test_lower_boundary_must_be_an_edge_not_just_a_face(self):
        from types import SimpleNamespace as NS
        from razvertka.elements.cone_03.model import check_boundaries
        face = NS(GetDistanceToPoint=lambda *pt: 0.,LimitingEdges=())
        com = NS(query=lambda x,interface:x)
        with self.assertRaises(RuntimeError):
            check_boundaries(com,face,self.p,[NS(GetDistanceToPoint=lambda *pt: 0.)])


    def test_rotated_sketch_keeps_line_ids_when_local_axes_switch(self):
        from contextlib import nullcontext
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        from razvertka.elements.cylinder_02 import model
        # v24 swaps sketch axes when crossing onto an orthogonal base plane.
        old = [(159., 188.), (0., 280.), (-159., 228.), (-159., -5.), (159., -5.)]
        target = [(260., -159.), (260., 0.), (149., 159.), (-5., 159.), (-5., -159.)]
        sketch = NS(GetPointProjectionToXY=lambda x,y,z: (True, x, z))
        com = NS(query=lambda obj, interface: obj)
        for mask in range(32):
            lines = []
            for i, a in enumerate(old):
                b = old[(i+1)%5]
                if mask & (1<<i):
                    a,b = b,a
                lines.append(NS(X1=a[0], Y1=a[1], X2=b[0], Y2=b[1], Update=lambda: True))
            geo = NS(LineSegments=NS(Count=5, Item=lambda i: lines[(i+3)%5]))
            with patch.object(model, "edit_sketch", return_value=nullcontext((None,geo))):
                model._contour(com, sketch, [(x,0,z) for x,z in target], lambda: None,
                               original_points=old)
            for i, line in enumerate(lines):
                a,b = target[i], target[(i+1)%5]
                if mask & (1<<i):
                    a,b = b,a
                self.assertEqual((line.X1,line.Y1,line.X2,line.Y2), (*a,*b))
