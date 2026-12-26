import math
from types import SimpleNamespace as NS
import unittest

from razvertka.elements.shaped_rect.geometry import Rectangle
from razvertka.elements.section_model import check_vertices, contact_pair, check_cut_plane


class RectangleTopology(unittest.TestCase):
    def setUp(self):
        self.p = Rectangle(A=200., B=160., H=300., s=2., L=6., Rv=8., P=13., C1=15., C2=10.)

    def test_verify_both_surfaces_at_every_flat_boundary(self):
        p = self.p
        # The neutral line of a quarter bend has radius 9 mm.
        x,y = 100.,13.
        vertices = []
        for piece in p.profile():
            for depth in (0.,2.):
                v = piece.point(0.,depth)[0]
                for z in p.limits(v):
                    vertices.append((x-depth,y,z))
            y += piece.length(1.)
        self.assertAlmostEqual(y, 715.9836788525491)
        for depth in (0.,2.):
            for z in p.limits(102.-depth):
                vertices.append((x-depth,y,z))
        self.assertEqual(len(vertices),52)
        check_vertices(p, list(reversed(vertices)))
        for i in (0,5,18,34,47,51):
            changed = vertices.copy()
            a,b,c = changed[i]
            changed[i] = a,b,c+.002
            with self.subTest(index=i), self.assertRaises(RuntimeError):
                check_vertices(p,changed)

    def test_two_faces_must_touch_all_along_the_lap(self):
        p = self.p
        def sheet(x,y,z):
            return 0. if abs(x-100.)<.0001 and y>=13. else 1.
        def lip(x,y,z):
            return 0. if 13.<=y<=19. else 1.
        def gap(x,y,z):
            return 1. if abs(y-16.)<.01 and z>245. else lip(x,y,z)
        for other,ok in ((lip,True),(gap,False),(sheet,False)):
            faces = [NS(GetDistanceToPoint=f) for f in (sheet,other)]
            if ok:
                contact_pair(faces,p)
            else:
                with self.assertRaises(RuntimeError):
                    contact_pair(faces,p)

    def test_check_cut_plane(self):
        p = self.p
        for top,angle in [(False,10.),(True,-15.)]:
            z = p.limits(-80.)[top]
            check_cut_plane(p,top,-80.,z,math.tan(math.radians(-angle)),0.,1.)
            for dz,nx,ny in ((.005,-math.tan(math.radians(angle)),0.),(0.,0.,0.),
                              (0.,-math.tan(math.radians(angle)),.01)):
                with self.assertRaises(RuntimeError):
                    check_cut_plane(p,top,-80.,z+dz,nx,ny,1.)
