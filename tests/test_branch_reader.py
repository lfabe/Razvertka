"""Check projected contour readback independently of the sketch axes."""
from math import cos,dist,radians,sin
from unittest import TestCase
from uuid import uuid4
from dataclasses import replace

from razvertka.catalog import application_catalog
from razvertka.composite.records import Child,dump,load,element_for
from razvertka.elements.tee_03.adapter import Tee3
from razvertka.elements.tee_03.legs import Run,Tap
from razvertka.elements.tee_03.reader import recover_tool
from razvertka.elements.tee_03.model import stations
from razvertka.record import Record
from .branch_cases import inset,seated


class CutReadback(TestCase):
    def test_only_boolean_failure_on_the_saddle_permits_shorter_tool(self):
        from types import SimpleNamespace as Obj
        from razvertka.elements.tee_03.model import saddle_settings,update_tool
        m = Tee3().prepare(dict(seated(),A=90.,B2=180.,L1=321.)).members[1]
        p = Tap().prepare(dict(m.inputs)).geometry
        first,second,*_ = saddle_settings(p,True)
        self.assertEqual(second,(True,76.5))
        self.assertGreater(first[1],second[1])
        cut = Obj(Valid=False,Update=lambda:False)
        self.assertFalse(update_tool(cut,Obj(ObjectError=34),main=False))
        for code,main in ((34,True),(54,False),(0,False)):
            with self.assertRaises(RuntimeError):
                update_tool(cut,Obj(ObjectError=code),main=main)
        cut.Valid,cut.Update = True,lambda:True
        self.assertTrue(update_tool(cut,Obj(ObjectError=0),main=False))

    def test_opposite_normal_preserves_saddle_axis_and_swaps_depths(self):
        from razvertka.elements.tee_03.reader import check_depth
        from razvertka.elements.tee_03.model import saddle_settings
        for v in (seated(),dict(inset(),B2=75.),dict(inset(),A=90.)):
            m = Tee3().prepare(v).members[1]
            p = Tap().prepare(dict(m.inputs)).geometry
            t = p.station*p.b
            center = tuple(x+t*d for x,d in zip(p.axis_point,p.axis))
            for initial in (True,False):
                settings = list(saddle_settings(p,initial))
                self.assertEqual(settings[0],(initial,p.depth(True)))
                self.assertEqual(len(set(settings)),4)
                self.assertEqual({d for d,_ in settings},{False,True})
                for direction,depth in settings:
                    angle = p.tool_angle if direction else p.angle
                    a,c,z = recover_tool(angle,center,-1,direction)
                    self.assertAlmostEqual(a,p.angle)
                    self.assertAlmostEqual(c,p.offset)
                    self.assertAlmostEqual(z,p.station)
                    check_depth(p,center,depth,depth,direction)
            if p.b:
                short = (p.diameter/2+p.thickness)*p.a+1.
                check_depth(p,center,short,p.depth(True),False)
                with self.assertRaises(ValueError):
                    check_depth(p,center,p.depth(True),short,False)
        with self.assertRaises(ValueError):
            recover_tool(60.,(0.,0.,200.),1,False)

    def test_edge_deviation_only_reported_on_the_confirmed_trim_boundary(self):
        from types import SimpleNamespace as Obj
        from razvertka.elements.tee_03.model import flat_distance
        rim = Obj(distance=lambda pt:.00114434)
        def at(value):
            return Obj(GetDistanceToPoint=lambda *xyz:value)
        pt = (48.,36.,161.)
        self.assertEqual(flat_distance(rim,[at(0.)],[at(1e-8)],pt),.00114434)
        for wall,cut in ((.002,.001),(0.,.00101),(-1.,0.),(.005,.005)):
            with self.assertRaises(RuntimeError):
                flat_distance(rim,[at(wall)],[at(cut)],pt)
        with self.assertRaises(RuntimeError):
            flat_distance(Obj(distance=lambda pt:float('inf')),[at(0.)],[at(0.)],pt)

    def test_only_the_current_build_can_report_member_measurements(self):
        from unittest.mock import patch,Mock
        from razvertka.kompas_v24.kit_backend import KitBackend
        backend = KitBackend(Mock())
        block = ('Контроль стыка.',)
        with patch('razvertka.kompas_v24.kit_backend.assembly.verify_joints',return_value=block):
            backend.notices['tap'] = 'Отклонение седловины.'
            self.assertEqual(backend.verify_joints(None),(*block,'Отклонение седловины.'))
            backend.exclusive(None,on_success=None)
            self.assertEqual(backend.verify_joints(None),block)

    def test_distance_uses_bounded_edge_even_when_face_projection_is_wrong(self):
        from types import SimpleNamespace as Obj
        from razvertka.elements.tee_03.model import Rim
        def edge(index,d):
            return Obj(Reference=index,MathCurve=Obj(GetDistanceToPoint=lambda *args:d))
        face = Obj(LimitingEdges=[edge(1,-1.),edge(2,.00000008)],GetDistanceToPoint=lambda *args:.02294)
        api = Obj(query=lambda obj,_:obj)
        self.assertEqual(Rim(api,[face]).distance((68.,2.,181.)),.00000008)
        face.GetDistanceToPoint = lambda *args:0.
        face.LimitingEdges = [edge(3,.003)]
        self.assertGreater(Rim(api,[face]).distance((0.,0.,0.)),.001)

    def test_axis_intercept_is_independent_of_distance_along_tool(self):
        for inputs in (inset(),seated(),dict(inset(),A=90.,C=-30.)):
            layout = Tee3().prepare(inputs)
            for m,e in zip(layout.members,(Run(),Tap())):
                p = e.prepare(dict(m.inputs)).geometry
                for t in (-190.,0.,85.):
                    xyz = tuple(v+t*d for v,d in zip(p.axis_point,p.axis))
                    a,offset,z = recover_tool(p.tool_angle,xyz,p.sign)
                    self.assertAlmostEqual(z,m.inputs['Z'])
                    self.assertAlmostEqual(offset,inputs['C'])
                    self.assertAlmostEqual(a,inputs['A'])
        for bad in ((0.,(0.,0.,0.),1),(93.,(0.,0.,1.),1),(45.,(0.,0.,1.),-1),
                    (90.,(0.,0.,float('nan')),1)):
            with self.assertRaises(ValueError):
                recover_tool(*bad)

    def test_neutral_stations_cover_lap_and_both_tool_edges(self):
        for inputs in (inset(),seated()):
            for m,e in zip(Tee3().prepare(inputs).members,(Run(),Tap())):
                p = e.prepare(dict(m.inputs)).geometry
                for inner in (False,True):
                    samples = list(stations(p,inner))
                    self.assertGreaterEqual(len(samples),40)
                    for folded,flat in samples:
                        self.assertAlmostEqual(p.tool_radius_at(*folded),p.cutter)
                        self.assertAlmostEqual(flat[0],p.diameter/2-p.thickness*inner)
                        self.assertAlmostEqual(flat[2],folded[2])
                        self.assertTrue(-1e-9<=flat[1]<=p.blank_length+1e-9)
                    if e.key==Tap.key:
                        self.assertAlmostEqual(samples[0][1][1],0.)
                        self.assertAlmostEqual(samples[-1][1][1],p.blank_length)
                        r = p.diameter/2+p.thickness*(1-inner)
                        theta = radians(p.seam_angle)+2*p.lap/p.diameter
                        self.assertLess(dist(samples[-1][0][:2],(r*cos(theta),r*sin(theta))),1e-8)

    def test_role_ownership_and_typed_roundtrip(self):
        e = element_for('tee.03',1)
        self.assertIsInstance(e,Tee3)
        for m in e.prepare(inset()).members:
            adapter = application_catalog().get(m.key)
            self.assertNotIn(adapter,application_catalog().list_ready())
            p = adapter.prepare(dict(m.inputs))
            ops = {k:k for k in adapter.role_types}
            r = Record(str(uuid4()),p.input,p.seam,p.sheet,ops,element=adapter.key)
            c = Child(2,str(uuid4()),'branch.a3d',m.role,1,r)
            self.assertEqual(c,load(dump(c)))
            with self.assertRaises(ValueError):
                adapter.unpack(replace(r,features={'profile':'x','shell':'y'}))

    def test_a_second_hole_in_the_far_wall_is_not_accepted(self):
        from razvertka.elements.tee_03.reader import check_depth
        for v in (inset(),seated(),dict(inset(),A=90.)):
            for m,e in zip(Tee3().prepare(v).members,(Run(),Tap())):
                p = e.prepare(dict(m.inputs)).geometry
                t = 2. if p.sign==1 else p.station*p.b
                center = tuple(x+t*d for x,d in zip(p.axis_point,p.axis))
                check_depth(p,center,p.depth(True),p.depth(False))
                with self.assertRaises(ValueError):
                    check_depth(p,center,p.depth(True),1.)
                if p.sign==1:
                    with self.assertRaises(ValueError):
                        check_depth(p,center,p.diameter,p.depth(False))
