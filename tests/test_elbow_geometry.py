"""Independent checks of planes, dimensions and measured inputs for elbow 271."""
from dataclasses import replace
import math
import unittest

from razvertka.catalog import application_catalog
from razvertka.composite.inspect import DimensionConflict
from razvertka.composite.model import KitError
from razvertka.elements.elbow_01.adapter import Elbow
from razvertka.elements.elbow_01.geometry import solve
from tests.elbow_cases import nominal, measured


def shapes(layout):
    catalog = application_catalog()
    return [catalog.get(m.key).prepare(dict(m.inputs)).geometry for m in layout.members]


class Geometry(unittest.TestCase):
    def point(self, p, q):
        self.assertLess(math.dist(p, q), 1e-8)

    def test_reference(self):
        layout = solve(nominal())
        self.assertEqual(layout.key, 'elbow.01')
        self.assertEqual([m.role for m in layout.members], ['inlet', 'sector01', 'sector02', 'outlet'])
        self.assertEqual([m.key for m in layout.members], ['cylinder.02', 'cylinder.03',
                                                          'cylinder.03', 'cylinder.02'])
        self.assertEqual(len(layout.joints), 3)
        for obj, height in zip(shapes(layout), (207.179676972, 214.35935394, 214.35935394, 257.179676972)):
            self.assertAlmostEqual(obj.height, height)
            self.assertAlmostEqual(obj.angle, 15.)
        for obj in shapes(layout)[1:-1]:
            self.assertAlmostEqual(obj.lower_angle, 15.)
            self.assertEqual(obj.rotation, 0.)
            self.assertAlmostEqual(obj.low, 107.179676972)
        self.point(layout.joints[0].center, (300., 80.384757729, 0.))
        self.point(layout.joints[-1].center, (80.384757729, 300., 0.))
        for member, obj, center in zip(layout.members[::3], shapes(layout)[::3],
                                       ((300., -100., 0.), (-150., 300., 0.))):
            self.point(member.pose.point((0, 0, obj.stock)), center)

    def test_basis_and_immutable_snapshot(self):
        raw = nominal(D='196,0', basis='inner')
        raw['m'] = '2'
        layout = solve(raw)
        self.assertEqual(raw['D'], '196,0')
        raw['D'] = 555.
        self.assertEqual(layout.inputs['D'], 196.)
        self.assertIs(type(layout.inputs['m']), int)
        self.assertEqual(shapes(layout), shapes(solve(nominal())))
        for member in layout.members:
            self.assertEqual(member.inputs['basis'], 'inner')
            with self.assertRaises(TypeError):
                member.inputs['B'] = 0.

    def test_all_joint_planes_and_paired_rims(self):
        for data in (nominal(), nominal(1, A=180., L1=0., L2=0., B1=0., B3=359.9),
                     nominal(4, D=196., basis='inner', A=73., L2=0., R=214., B5=275.)):
            layout = solve(data)
            members, parts = layout.members, shapes(layout)
            self.assertEqual(len(layout.joints), data['m']+1)
            for m in members:
                a,b,c = m.pose.x
                d,e,f = m.pose.y
                self.point((b*f-c*e, c*d-a*f, a*e-b*d), m.pose.z)
                for vector in (m.pose.x, m.pose.y, m.pose.z):
                    self.assertAlmostEqual(math.hypot(*vector), 1.)
            self.assertAlmostEqual(-sum(a*b for a,b in zip(members[0].pose.z, members[-1].pose.z)),
                                   math.cos(math.radians(data['A'])))
            for i, joint in enumerate(layout.joints):
                a, b = members[i:i+2]
                p, q = parts[i:i+2]
                self.assertEqual((joint.first, joint.second), (a.role, b.role))
                self.assertAlmostEqual(math.hypot(*joint.normal), 1.)
                for rho in (100., 98., 102.):
                    for k in range(0, 360, 3):
                        x = rho*math.cos(math.radians(k))
                        y = rho*math.sin(math.radians(k))
                        z1 = p.limits(x, y)[1] if i else p.stock-p.height_at(x)
                        z2 = q.limits(x, y)[0] if i < data['m'] else q.stock-q.height_at(x)
                        point = a.pose.point((x, -y if i else y, z1))
                        self.point(point, b.pose.point((x, -y, z2)))
                        self.assertAlmostEqual(sum((v-o)*n for v,o,n in
                                                   zip(point, joint.center, joint.normal)), 0.)

    def test_rejects_invalid_and_extra_fields(self):
        for key, value in [('m', 0), ('m', True), ('m', 1.5), ('m', 1e100), ('D', 0), ('s', -1),
                           ('L', float('inf')), ('R', 100.), ('L1', -1.), ('L2', -5.), ('A', 0.),
                           ('A', 181.), ('basis', 'auto'), ('B1', -1.), ('B4', 360.), ('B5', 0.)]:
            with self.subTest(key=key, value=value), self.assertRaises(KitError) as err:
                solve(dict(nominal(), **{key: value}))
            self.assertEqual(err.exception.code, 'INVALID_INPUT')
        raw = nominal()
        del raw['B2']
        with self.assertRaises(KitError):
            solve(raw)

    def test_sectors_include_protruding_lip(self):
        with self.assertRaises(KitError):
            solve(nominal(R=101., B2=180.))

    def test_inverse_and_seam_lock(self):
        element = Elbow()
        for data in (nominal(), nominal(1, D=196., basis='inner', A=180., L1=0., B3=359.9),
                     nominal(5, A=60., R=222., B3=120., B6=271.)):
            layout = element.prepare(data)
            actual = element.recover(measured(layout), data['basis'])
            self.assertEqual(actual.keys(), data.keys())
            for k in data:
                if k != 'basis':
                    self.assertAlmostEqual(actual[k], data[k])
            self.assertEqual(set(element.editable_fields('root', data)), set(data))
            for i,m in enumerate(layout.members, 1):
                self.assertEqual(element.editable_fields(m.role, data), (f'B{i}',))
                self.assertEqual(m.inputs['B'], data[f'B{i}'])
            self.assertEqual(element.recover(measured(layout), 'outer')['D'], 200.)

    def test_independent_allowances(self):
        layout = solve(nominal())
        ms = measured(layout)
        ms['sector01'] = replace(ms['sector01'], shift=1.5)
        ms['sector02'] = replace(ms['sector02'], shift=-1.)
        adjusted = Elbow().plan_change(nominal(), ms)
        for before, after, shift in zip(layout.members, adjusted.members, (0., 1.5, -1., 0.)):
            self.point(after.pose.point((0, 0, shift)), before.pose.origin)
        with self.assertRaises(KitError):
            Elbow().plan_change(nominal(1), ms)
        ms['sector02'] = replace(ms['sector02'], shift=-5.)
        with self.assertRaises(KitError):
            Elbow().plan_change(nominal(), ms)

    def test_conflicts_keep_independent_measurements(self):
        for role, prop, value, key in [('inlet','D',205.,'D'), ('outlet','s',1.,'s'),
                                       ('sector01','A3',180.,'A3'), ('sector02','A2',10.,'A'),
                                       ('sector01','H',230.,'R'), ('outlet','L',7.,'L')]:
            ms = measured(solve(nominal()))
            ms[role] = replace(ms[role], **{prop:value})
            with self.subTest(key=key), self.assertRaises(DimensionConflict) as error:
                Elbow().recover(ms, 'outer')
            self.assertIn(key, error.exception.conflicts)
            self.assertEqual(error.exception.actual['B4'], 90.)

    def test_refuses_incomplete_and_unfolded(self):
        for edits in ({'unfolded':True}, {'errors':{'H':'?'}}, {'H':None}, {'B':float('nan')}):
            ms = measured(solve(nominal()))
            ms['sector02'] = replace(ms['sector02'], **edits)
            with self.assertRaises(KitError):
                Elbow().recover(ms, 'outer')
