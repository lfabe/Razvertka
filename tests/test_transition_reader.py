"""Check that the physical edge contributes to the editing decision."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from razvertka.elements.transition_01.adapter import Transition1
from razvertka.elements.transition_01.geometry import Layout,Transition
from razvertka.elements.transition_01.reader import measure


class ReadTransition(TestCase):
    def test_confirm_folded_width_and_signed_manual_changes(self):
        from razvertka.elements.transition_01 import reader
        e = Transition1()
        p = Transition(X=18.,Y=-12.,H=480.)
        t = Layout(p)
        saved = e.prepare(dict(basis='outer',**vars(Transition())))
        record = SimpleNamespace(input=saved.input,seam=saved.seam)
        snapshot = SimpleNamespace(unfolded=False)
        data = (('profiles',),t)
        with patch.object(reader,'read_shell',return_value=data), patch.object(
                reader,'read_seam',return_value=6.) as check:
            measured = measure(None,snapshot,record,e)
            check.assert_called_once()
            self.assertTrue(measured.complete)
            self.assertEqual(measured.changes,dict(X=(0.,18.),Y=(0.,-12.),H=(400.,480.)))
            self.assertEqual(measured.profiles,t.profiles)
        with patch.object(reader,'read_shell',return_value=data), patch.object(
                reader,'read_seam',side_effect=ValueError('Разрыв')):
            bad = measure(None,snapshot,record,e)
            self.assertFalse(bad.complete)
            self.assertIn('Разрыв',bad.errors['model'])
            self.assertIsNone(bad.L)

    def test_native_rebend_can_join_two_or_three_short_cut_segments(self):
        from math import log,expm1
        from razvertka.elements.cone_05.reader import spans_on_lip,check_spans
        p = Layout(Transition(A=90.,B=75.,D=50.,H=300.,R=18.,F=48.,s=1.,L=2.))
        def z(i):
            return 300*expm1(log(.72)*i/48)/-.28
        def edge(i,j):
            def point(r):
                return (True,*p.contact(z(j)+(z(i)-z(j))*r,1.))
            curve = SimpleNamespace(ParamMin=0.,ParamMax=1.,GetPoint=point)
            return SimpleNamespace(IsStraight=False,IsArc=False,MathCurve=curve)
        com = SimpleNamespace(query=lambda e,_:e)
        def face(area):
            return SimpleNamespace(IsPlanar=False,GetDistanceToPoint=lambda *args:0.,
                                   GetArea=lambda _:area)
        lip,main = face(2.),face(50.)
        ends = [0,2,4,7,10,13,16,19,22,*range(24,49,2)]
        lip.LimitingEdges = [edge(i,j) for i,j in zip(ends,ends[1:])][::-1]
        self.assertEqual(len(lip.LimitingEdges),21)
        spans = spans_on_lip(com,[main,lip],p.cone,p)
        self.assertEqual(len(spans),48)
        self.assertTrue(all(len(s)==9 for s in spans))
        self.assertAlmostEqual(check_spans(p.cone,spans),2.)
        with self.assertRaises((ValueError,RuntimeError)):
            lip.LimitingEdges.pop(4)
            check_spans(p.cone,spans_on_lip(com,[main,lip],p.cone,p))
