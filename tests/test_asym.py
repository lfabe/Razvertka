"""Check the asymmetric tee against the drawing, independent of sketch placement."""
from math import atan,atan2,cos,degrees,dist,hypot,radians,sin,tan
from unittest import TestCase

from razvertka.composite.model import KitError
from razvertka.composite.inspect import DimensionConflict
from razvertka.elements.tee_05.adapter import Tee5
from razvertka.elements.tee_05.geometry import junction
from .asym_cases import unequal,shifted
from .test_fork import dimensions,section


class TeeSections(TestCase):
    def test_section_plane_and_offset_from_manual(self):
        for v,expected in ((unequal(),(9.934645,12.053519,24.558576,-7.242620,374.451832,
                                      149.885553,225.937308,150.060436,149.957835,.245905)),
                           (shifted(),(9.251211,7.715328,27.720042,5.236555,424.289535,
                                      159.953584,240.107815,160.039278,159.981782,.121356))):
            layout = Tee5().prepare(v)
            self.assertEqual([m.role for m in layout.members],['central','inclined'])
            first,second = layout.members
            tr,p = map(section,layout.members)
            b,f,A = atan(tr.k),atan(p.k),radians(v['Ar'])
            u,q = A+f,A-f
            g,h = sin(q-b),sin(u+b)
            e = atan2((sin(u)-sin(b))*g+(sin(b)+sin(q))*h,
                      (cos(u)+cos(b))*g+(cos(b)+cos(q))*h)
            cut = junction(v)
            self.assertAlmostEqual(cut.angle,degrees(e),places=9)
            self.assertAlmostEqual(cut.offset,layout.joints[0].center[0])
            self.assertAlmostEqual(tr.offset,-cut.offset)
            self.assertAlmostEqual(p.offset,cut.offset*cos(A))
            self.assertAlmostEqual(tr.bottom/2*cos(b),v['dp']/2*cos(f)+v['Lp']*sin(f))
            self.assertAlmostEqual(first.inputs['C1'],0.)
            self.assertAlmostEqual(first.inputs['C2'],90.-degrees(e))
            self.assertAlmostEqual(second.inputs['C1'],v['Ar'])
            self.assertAlmostEqual(second.inputs['C2'],90.+degrees(e)-v['Ar'])
            for actual,ref in zip((degrees(b),degrees(f),cut.angle,cut.offset,p.height,
                                   (tr.bottom**2/4-tr.offset**2)**.5,
                                   (tr.bottom/2+cut.offset)/(tan(e)+tr.k),tr.bottom/2,
                                   p.bottom/2,cut.step),expected,strict=True):
                self.assertLess(abs(actual-ref),1e-6)
            for m,r,goal in ((first,tr,(0.,0.,v['Ltr'])),
                             (second,p,(-sin(A)*v['Lp'],0.,cos(A)*v['Lp']))):
                self.assertLess(dist(m.pose.point((0.,0.,r.datum+r.height)),goal),1e-9)

    def test_zero_offset_with_different_axes(self):
        v = dict(unequal(),dp=160.,Lp=400.,Ar=45.)
        cut = junction(v)
        self.assertAlmostEqual(cut.angle,22.5)
        self.assertAlmostEqual(cut.offset,0.)
        self.assertAlmostEqual(cut.step,0.)
        for m in Tee5().prepare(v).members:
            self.assertAlmostEqual(m.inputs['X'],0.)

    def test_two_bases_independent_slope_corrections_and_inverse(self):
        for v in (unequal(),shifted()):
            kit = Tee5()
            layout = kit.prepare(v)
            a,b = map(section,layout.members)
            inner = dict(v,basis='inner',Dtr=v['Dtr']-2*a.step,dtr=v['dtr']-2*a.step,
                         dp=v['dp']-2*b.step)
            self.assertNotAlmostEqual(a.step,b.step)
            for m,n in zip(layout.members,kit.prepare(inner).members):
                self.assertLess(dist(m.pose.origin,n.pose.origin),1e-9)
                self.assertAlmostEqual(section(n).bottom,section(m).bottom)
                self.assertAlmostEqual(section(n).top,section(m).top)
            for current in (v,inner):
                measured = {m.role:dimensions(m) for m in kit.prepare(current).members}
                for target in (v,inner):
                    actual = kit.recover(measured,target['basis'])
                    self.assertEqual(set(target),set(actual))
                    for k in kit.fields:
                        self.assertAlmostEqual(target[k],actual[k])

    def test_reject_incompatible_measured_dimensions(self):
        e = Tee5()
        for role,key in (('central','X'),('central','C1'),('inclined','C2'),
                         ('inclined','D'),('inclined','H'),('inclined','X')):
            measured = {m.role:dimensions(m) for m in e.prepare(unequal()).members}
            m = measured[role]
            setattr(m,key,getattr(m,key)+.3)
            with self.subTest(role=role,key=key),self.assertRaises(KitError):
                e.recover(measured,'outer')
        for key in ('s','L'):
            measured = {m.role:dimensions(m) for m in e.prepare(unequal()).members}
            setattr(measured['central'],key,3.)
            with self.assertRaises(DimensionConflict):
                e.recover(measured,'outer')

    def test_conflict_does_not_hide_a_separate_bevel_edit(self):
        kit = Tee5()
        for field in ('s','L'):
            for basis in ('inner','outer'):
                measured = {m.role:dimensions(m) for m in kit.prepare(unequal()).members}
                leg = measured['inclined']
                setattr(leg,field,getattr(leg,field)+1.)
                with self.assertRaises(DimensionConflict) as exc:
                    kit.recover(measured,basis)
                self.assertEqual(set(exc.exception.conflicts),{field})
                leg.C2 += .3
                with self.subTest(field=field,basis=basis),self.assertRaises(KitError) as exc:
                    kit.recover(measured,basis)
                self.assertEqual(exc.exception.code,'INCONSISTENT')

    def test_central_dimensions_use_the_form_labels(self):
        with self.assertRaisesRegex(KitError,'Dtr > dtr.*Ltr ≥ 2s'):
            Tee5().prepare(dict(unequal(),Ltr=3.))

    def test_lap_from_base_to_free_end_and_rights(self):
        e = Tee5()
        self.assertEqual(e.editable_fields('central'),('B1',))
        self.assertEqual(e.editable_fields('inclined'),('B2',))
        with self.assertRaises(KitError):
            e.editable_fields('left')
        for v in (unequal(),shifted()):
            for m in e.prepare(v).members:
                p = section(m)
                for i in range(17):
                    lo,hi = [p.boundary(end,i/16) for end in (False,True)]
                    self.assertAlmostEqual(m.pose.point(lo)[2],0.)
                    self.assertAlmostEqual(hi[-1],p.datum+p.height)
                    for x,y,z in (lo,hi,p.contact(i/16,(lo[-1]+hi[-1])/2)):
                        self.assertAlmostEqual(p.radius(z),hypot(x,y))
                        self.assertAlmostEqual(p.radius(z)*atan2(y,x),v['L']*i/16)

    def test_reject_unbuildable_sections(self):
        for change in (dict(Dtr=150.),dict(dtr=0.),dict(Ltr=3.),dict(Lp=0.),dict(Lp=75.),
                       dict(dp=-1.),dict(dp=315.),dict(Ar=0.),dict(Ar=1.),dict(Ar=90.),
                       dict(B1=99.),dict(B2=300.),dict(B1=360.),dict(s=0.),dict(L=0.),
                       dict(Ltr=float('inf')),dict(dp=None),dict(basis='test')):
            with self.subTest(change=change),self.assertRaises(KitError):
                Tee5().prepare(dict(unequal(),**change))
