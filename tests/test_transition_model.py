"""Geometry and API7 invariants for the transition shell."""
from math import hypot, tan
from types import SimpleNamespace
from unittest import TestCase

from razvertka.elements.transition_01.geometry import Layout,Transition
from razvertka.elements.transition_01.model import stations, check_development
from razvertka.kompas_v24.section import _read_edge


class TransitionNativeTests(TestCase):
    def test_v24_loft_rulings_use_unit_intervals_for_straight_segments(self):
        from razvertka.elements.transition_01.model import _reposition
        supplied = {}
        def write(index,first,x,y,z,t,owner):
            supplied[index,first] = t
            return True
        loft = SimpleNamespace(GetEdgePointParam=lambda *args:(True,0.,0.,0.,0.,None),
                               SetEdgePointParam=write)
        _reposition(loft,Layout(Transition()))
        self.assertEqual(len(supplied),42)
        for first in (True,False):
            self.assertAlmostEqual(supplied[2,first],.7330382858)
            self.assertAlmostEqual(supplied[3,first],1.7330382858)
            self.assertAlmostEqual(supplied[21,first],10.4201418289)

    def test_upper_sketch_height(self):
        edge = SimpleNamespace(IsSketchEdge=True,IsStraight=True,GetPoint=lambda end:(True,1.,float(end),400.))
        self.assertEqual(_read_edge(edge,400.).length(),1.)
        with self.assertRaises(ValueError):
            _read_edge(edge)
        with self.assertRaises(ValueError):
            _read_edge(edge,400.1)

    def test_generator_and_straight_rim_lengths_on_the_developed_sheet(self):
        model = Layout(Transition())
        rulers,flats = stations(model)
        self.assertEqual(len(rulers),21)
        self.assertEqual(len(flats),8)
        self.assertAlmostEqual(rulers[0],model.cone.generator(model.cone.b))
        self.assertAlmostEqual(rulers[2],hypot(400.,20.+.055*tan(.006),104.-.055))
        self.assertTrue(all(x>=400. for x in rulers))
        check_development(model,rulers+flats+[2.,2.])
        for bad in (rulers+flats[:-1],rulers[1:]+flats,[0.]*(len(rulers)+len(flats))):
            with self.assertRaises(ValueError):
                check_development(model,bad)
