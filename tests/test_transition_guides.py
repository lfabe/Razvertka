"""The parent record never supplies a dimension missing from the sketches."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from razvertka.elements.transition_01.adapter import Transition1
from razvertka.elements.transition_01.geometry import Layout, Transition
from razvertka.elements.transition_01.guides import recover, guide_points


def reversed_wire(w):
    return [replace(seg,start=seg.end,end=seg.start,sweep=-seg.sweep) for seg in w[::-1]]


class TransitionReadTests(TestCase):
    def test_rounded_rulings_do_not_shift_a_small_seam(self):
        p = Transition(A=90.,B=75.,D=50.,H=300.,R=18.,F=48.,s=1.,L=2.)
        t = Layout(p)
        raw = [(*[round(v,7) for v in x],0.) for x in guide_points(t)]
        seen = recover(Layout,[reversed_wire(w) for w in t.profiles],raw,p.s)
        self.assertEqual(Transition1.differences(vars(p),vars(seen.inputs),'outer'),{})
        self.assertAlmostEqual(seen.inputs.F,p.F,places=10)
        self.assertAlmostEqual(seen.inputs.L,p.L,places=10)

    def test_actual_sizes_from_mixed_curves_and_rulings(self):
        for f in (48.,139.,221.,321.):
            p = Transition(X=15.,Y=-10.,A=320.,B=260.,D=220.,H=540.,R=56.,s=2.,F=f,L=7.)
            t = Layout(p)
            pts = guide_points(t)
            self.assertEqual(len(pts),44)
            self.assertEqual(pts[0],(*t.profiles[0][0].start,0.))
            self.assertEqual(pts[3],(*t.profiles[1][0].end,540.))
            raw = [(*[round(v,7) for v in x],float(i//2)) for i,x in enumerate(pts)]
            seen = recover(Layout,[reversed_wire(w) for w in t.profiles],raw,2.)
            for k,v in vars(p).items():
                self.assertAlmostEqual(getattr(seen.inputs,k),v,places=5)

    def test_mixed_placements_broken_edges_and_moved_generators_are_not_accepted(self):
        t = Layout(Transition())
        a,b = t.profiles
        pts = guide_points(t)
        broken = [*a]
        broken[3] = replace(a[3],end=(a[3].end[0]-.025,a[3].end[1]))
        changed = list(pts)
        x,y,z = changed[20]
        changed[20] = x+.1,y,z
        for sections,edges in [((a,b[1:]),pts),((b,a),pts),((a,b),pts[:-2]),((a,b),changed),
                               ((broken,b),pts),((a,Layout(Transition(F=55.)).profiles[1]),pts)]:
            with self.assertRaises(ValueError):
                recover(Layout,sections,edges,2.)

    def test_document_schema_and_precision(self):
        e = Transition1()
        values = dict(basis='outer',**vars(Transition()))
        p = e.prepare(values)
        self.assertEqual(e.key,'transition.01')
        self.assertEqual(p.geometry.inputs,Transition())
        self.assertNotIn('L',p.input)
        record = SimpleNamespace(features=dict.fromkeys(e.role_types),input=p.input,seam=p.seam,sheet=p.sheet)
        self.assertEqual(e.unpack(record).geometry.inputs,p.geometry.inputs)
        for changes in [dict(basis='inner'),dict(L=-1),dict(R='no'),dict(X=False),dict(H=0.)]:
            with self.assertRaises(ValueError):
                e.prepare(dict(values,**changes))
        left = SimpleNamespace(**values,fingerprint=(1,))
        other = SimpleNamespace(**dict(vars(left),fingerprint=(2,)))
        self.assertTrue(e.same(left,left))
        self.assertFalse(e.same(left,other))
        self.assertTrue(e.matches(left,p))
        self.assertFalse(e.matches(SimpleNamespace(**dict(values,F=48.0009)),p))
