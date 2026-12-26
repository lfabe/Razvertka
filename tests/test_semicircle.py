import math
from types import SimpleNamespace as NS
from unittest import TestCase

from razvertka.elements.section import Piece, match_profile
from razvertka.kompas_v24.section import _items, _read_edge


class Semicircle(TestCase):
    def test_reversed_edge_and_other_half_of_same_circle(self):
        expected = Piece((5.,10.),(-5.,10.),(0.,10.),math.pi)
        for reverse in (True,False):
            for sign in (1,-1):
                def midpoint(t):
                    self.assertAlmostEqual(t,3.)
                    return True,0.,10.+5.*sign,0.
                curve = NS(Radius=5.,GetCentre=lambda:(True,0.,10.,0.),
                           ParamMin=1.,ParamMax=5.,GetPoint=midpoint)
                edge = NS(GetPoint=lambda start: (True,5. if start!=reverse else -5.,10.,0.),
                          MathCurve=curve,GetLength=lambda _:math.pi*5.,
                          IsSketchEdge=True,IsStraight=False,IsArc=True)
                piece = _read_edge(edge)
                if sign==1:
                    self.assertEqual(match_profile([expected],[piece]),[(0,reverse)])
                else:
                    with self.assertRaises(ValueError):
                        match_profile([expected],[piece])

    def test_nearly_diametric_endpoints_still_require_the_measured_midpoint(self):
        r = 5.00035
        arc_length = 5.*math.pi+.00002
        delta = math.pi-arc_length/r
        def at(t):
            angle = -delta/4-t*arc_length/r
            return True,r*math.cos(angle),r*math.sin(angle),0.
        curve = NS(Radius=r,GetCentre=lambda:(True,0.,0.,0.),ParamMin=0.,ParamMax=1.,
                   GetPoint=at)
        edge = NS(GetPoint=lambda start: at(0. if start else 1.),
                  MathCurve=curve,GetLength=lambda _:arc_length,
                  IsSketchEdge=True,IsStraight=False,IsArc=True)
        expected = Piece((5.,0.),(-5.,0.),(0.,0.),math.pi)
        self.assertLess(math.dist(expected.start,at(0.)[1:3]),.001)
        self.assertLess(math.dist(expected.end,at(1.)[1:3]),.001)
        with self.assertRaises(ValueError):
            match_profile([expected],[_read_edge(edge)])

    def test_ambiguous_arc_rejects_nonplanar_or_bad_midpoint(self):
        for mid in ((0.,0.,0.),(0.,5.,1.),(0.,4.99,0.)):
            curve = NS(Radius=5.,GetCentre=lambda:(True,0.,0.,0.),ParamMin=0.,ParamMax=1.,
                       GetPoint=lambda _: (True,*mid))
            edge = NS(GetPoint=lambda start: (True,5. if start else -5.,0.,0.),
                      MathCurve=curve,GetLength=lambda _:math.pi*5.,
                      IsSketchEdge=True,IsStraight=False,IsArc=True)
            with self.assertRaises(ValueError):
                _read_edge(edge)

    def test_drawing_object_direction_during_edit(self):
        expected = Piece((5.,0.),(-5.,0.),(0.,0.),math.pi)
        api = NS(query=lambda value,typ:value)
        for reverse in (True,False):
            a,b = (180.,0.) if reverse else (0.,180.)
            x = -5. if reverse else 5.
            arc = NS(Xc=0.,Yc=0.,X1=x,Y1=0.,X2=-x,Y2=0.,Angle1=a,Angle2=b,Direction=reverse)
            geo = NS(LineSegments=NS(Count=0),Arcs=NS(Count=1,Item=lambda _:arc))
            self.assertEqual(match_profile([expected],[_items(api,geo)[0][0]]),[(0,reverse)])
            arc.Direction=not reverse
            with self.assertRaises(ValueError):
                match_profile([expected],[_items(api,geo)[0][0]])
