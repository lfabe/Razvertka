import math
import unittest
from unittest.mock import patch
from types import SimpleNamespace as S
import ruled_lap_v24 as m

class Obj(S):
    def Update(self): return True

class UnfoldParams:
    Unfold = False
    IsCreated = False
    def UpdateParam(self):
        self.IsCreated = True
        return True

def flat_face(z):
    return S(IsPlanar=True, GetArea=lambda unit: 50,
             GetNormal=lambda u,v: (True,0,0,1), GetPoint=lambda u,v: (True,0,0,z))

class Sketch(Obj):
    def BeginEdit(self): return self.fragment
    def EndEdit(self):
        self.ended = True
        return True
class Arc(Obj):
    def __getattr__(self, name):
        if len(name)==2 and name[0] in 'XY' and name[1] in '12':
            a=math.radians(getattr(self,'Angle'+name[1]))
            return getattr(self,name[0]+'c')+self.Radius*(math.cos if name[0]=='X' else math.sin)(a)
        raise AttributeError(name)
def arc(r):
    return S(cx=0.,cy=0.,radius=r,a=0.,b=1.0)

class Fake:
    def __init__(self, refuse=False):
        self.sol=Obj(IsSolid=True)
        self.op=Obj(Valid=True, Straighten=False, EdgesCount=3, ResultBodies=self.sol)
        self.plane=Obj()
        self.sketches=[]
        self.arcs=[]
        self.params=UnfoldParams()
        self.part=S(Valid=True, GetDefaultObject=lambda x:"XOY",Planes3D=S(Add=lambda x:self.plane),
            Sketchs=S(Add=self.as_sketch),SheetMetalLinearRuledShells=S(Add=lambda:self.op),
            SheetMetalRuledShells=S(Add=lambda:self.op),SheetMetalBendUnfoldParameters=self.params)
        self.op.ModelObjects=self.objects
        self.op.SetDepth=lambda direct,v: setattr(self.op,'depth',v)
        self.op.SetDraftValue=lambda direct,v: setattr(self.op,'draft',v)
        self.op.SetDraftOutward=lambda direct,v: setattr(self.op,'inward',v)
        self.strips=1
        self.height=2
        self.distance=0
        self.app=S(Documents=S(Add=self.new))
        self.refuse=refuse
    def new(self, kind, show):
        self.docargs=kind,show
        return S(TopPart=self.part,DocumentFrames=S(Item=lambda i:S(ZoomPrevNextOrAll=lambda opt:None)))
    def fit(self, document, doc, flat, p): pass
    def objects(self, kind):
        if kind==8:
            return (S(IsTopologyVertex=True,GetPoint=lambda:(True,0,0,0)),
                    S(IsTopologyVertex=True,GetPoint=lambda:(True,0,0,self.height)),
                    S(IsTopologyVertex=False,GetPoint=lambda:(True,0,0,400)))
        if self.params.Unfold:
            return [flat_face(z) for z in (0,2) for i in range(self.strips)]
        return [S(IsPlanar=True,IsCone=False,GetDistanceToPoint=lambda *p:0)] + [
            S(IsPlanar=False,IsCone=True,GetDistanceToPoint=lambda *p:self.distance) for i in range(8)]
    def as_sketch(self):
        sk=Sketch(fragment=S(ViewsAndLayersManager=S(Views=S(ActiveView=S(Arcs=S(Add=self.as_arc))))))
        self.sketches.append(sk)
        return sk
    def as_arc(self):
        item=Arc()
        self.arcs.append(item)
        return item
    def query(self,x,iface): return x
    def bounds(self,x):
        return (-150,-150,0,152.074,150,400) if not self.refuse else (-6,-6,0,6,8,400)

class TestNativeConstruction(unittest.TestCase):
    def test_gui_by_default_and_cli_dimensions(self):
        with patch('cone_dialog.show_dialog') as dialog, patch.object(m, 'generate') as generate:
            m.main([])
            dialog.assert_called_once()
            generate.assert_not_called()
            create, defaults, flat = dialog.call_args.args
            self.assertEqual(defaults,m.DEFAULT)
            self.assertFalse(flat)
            p=m.Parameters.for_cone(500,120,600,1.5,12)
            create(p,True)
            self.assertEqual(generate.call_args.args[1],p)
            self.assertTrue(generate.call_args.args[0].unfold)
            m.main('--dimensions 500 120 600 1,5 12'.split())
            dialog.assert_called_once()
            self.assertEqual(generate.call_args.args[1],p)
            self.assertFalse(generate.call_args.args[0].unfold)

    def test_custom_sizes_reach_kompas(self):
        f=Fake()
        p=m.Parameters.for_cone(500,120,600,1.5,12)
        f.bounds=lambda part: (-250,-250,0,250+p.radial_step(),250,600)
        f.part.ModelObjects=f.objects
        f.part.ResultBodies=f.sol
        with patch.object(m,'trim_lap') as trim, patch.object(m,'unfold') as unfold:
            m.build(f.app,f,[arc(250)]*4,None,'contact',p=p)
        self.assertEqual(f.op.depth,p.height)
        self.assertAlmostEqual(math.tan(math.radians(f.op.draft)),p.k)
        self.assertEqual(f.op.Thickness,p.thickness)
        trim.assert_called_once_with(f,f.part,f.op,f.part,p)
        self.assertIn(p,unfold.call_args.args)

    def test_operation(self):
        f=Fake()
        m.build(f.app,f,[arc(150)],[arc(40)],'pretrim',False,True)
        self.assertEqual(f.docargs,(4,True))
        self.assertEqual(f.plane.Offset,400.)
        self.assertTrue(all(s.ended for s in f.sketches))
        self.assertIs(f.op.Sketch,f.sketches[0])
        self.assertIs(f.op.Sketch2,f.sketches[1])
        self.assertFalse(f.op.Straighten)
        self.assertFalse(f.op.AutoSegmentation)
        self.assertEqual(f.op.Thickness,2)
        self.assertEqual(f.op.BendCoefficient,.5)
    def test_only_sketches_not_a_body(self):
        f=Fake()
        self.assertIsNone(m.build(f.app,f,[arc(150)],[arc(40)],'pretrim',True,False))
        self.assertFalse(hasattr(f.op,'Sketch'))
    def test_mutation_multiple_bodies(self):
        f=Fake()
        f.op.ResultBodies=(f.sol,f.sol)
        with self.assertRaisesRegex(RuntimeError,'одно твёрдое тело'):
            m.build(f.app,f,[arc(150)],[arc(40)],'pretrim',False,False)
    def test_restore_after_unfold_rejection(self):
        f=Fake()
        class Refused(UnfoldParams):
            @property
            def Unfold(self): return False
            @Unfold.setter
            def Unfold(self, value): self.requested = value
        f.params=f.part.SheetMetalBendUnfoldParameters=Refused()
        with self.assertRaisesRegex(RuntimeError,'разгибание'):
            m.build(f.app,f,[arc(150)],[arc(40)],'pretrim',False,True)
        self.assertFalse(f.op.Straighten)
        self.assertFalse(f.params.Unfold)
        self.assertFalse(f.params.requested)
    def test_angular_draft_operation(self):
        f=Fake()
        f.strips=4
        m.build(f.app,f,[arc(150)]*4,None,'angular')
        self.assertEqual(len(f.sketches),1)
        self.assertAlmostEqual(f.op.depth,400)
        self.assertAlmostEqual(math.tan(math.radians(f.op.draft)),.275)
        self.assertTrue(f.op.inward)
        self.assertFalse(f.op.KeepRadius)
        self.assertTrue(f.params.IsCreated)
        self.assertFalse(f.params.Unfold)
    def test_reject_false_positive_unfold_and_restore(self):
        f=Fake()
        f.height=400
        with self.assertRaisesRegex(RuntimeError,'не плоская'):
            m.build(f.app,f,[arc(150)],None,'angular',leave_flat=True)
        self.assertFalse(f.params.Unfold)
    def test_reject_missing_contact(self):
        f=Fake()
        f.distance=.005
        with self.assertRaisesRegex(RuntimeError,'нахлёста'):
            m.build(f.app,f,[arc(150)],None,'angular')
    def test_contact_trims_before_unfold(self):
        f=Fake()
        f.strips=4
        f.part.ModelObjects=f.objects
        f.part.ResultBodies=f.sol
        with patch.object(m,'trim_lap') as trim, patch.object(m,'check_seam') as measure:
            m.build(f.app,f,[arc(150)]*4,None,'contact')
        trim.assert_called_once_with(f,f.part,f.op,f.part,m.DEFAULT)
        measure.assert_called_once()
        self.assertTrue(f.params.IsCreated)
        self.assertFalse(f.params.Unfold)
    def test_measure_whole_edge_and_both_faces(self):
        def point(t):
            z = t*m.DEFAULT.height
            r = m.DEFAULT.R(z)
            a = (6 + bulge*math.sin(math.pi*t))/r
            return True,r*math.cos(a),r*math.sin(a),z
        curve=S(ParamMin=0.,ParamMax=1.,GetPoint=point)
        edge=S(IsArc=False,IsStraight=False,MathCurve=curve)
        cones=[S(IsCone=True,GetArea=lambda unit,j=i:j,GetDistanceToPoint=lambda *pt:0.)
               for i in range(8)]
        cones[0].LimitingEdges=[edge]
        bulge=0.
        m.check_seam(Fake(),cones)
        # v24 can represent a circular end rim as a spline after trimming.
        r=m.DEFAULT.R(0.)
        rim=S(ParamMin=0.,ParamMax=1.,GetPoint=lambda t:
              (True,r*math.cos(6*t/r),r*math.sin(6*t/r),-4e-8))
        cones[0].LimitingEdges.append(S(IsArc=False,IsStraight=False,MathCurve=rim))
        m.check_seam(Fake(),cones)
        bulge=.02
        with self.assertRaisesRegex(RuntimeError,'допуска'):
            m.check_seam(Fake(),cones)
        bulge=0.
        cones[-1].GetDistanceToPoint=lambda *pt:.01
        with self.assertRaisesRegex(RuntimeError,'Контакт'):
            m.check_seam(Fake(),cones)
    def test_reject_obviously_wrong_geometry(self):
        f=Fake(refuse=True)
        with self.assertRaisesRegex(RuntimeError,'габарит'):
            m.build(f.app,f,[arc(150)],[arc(40)],'pretrim',False,False)
if __name__=='__main__': unittest.main()
