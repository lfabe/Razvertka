"""ID 222. Check the interfaces of the actual 202 and 203 profiles without COM."""
import math
import unittest

from razvertka.catalog import application_catalog
from razvertka.elements.transition_02.geometry import solve
from razvertka.composite.model import KitError
from tests.duck_cases import nominal


def shapes(layout):
    catalog = application_catalog()
    return tuple(catalog.get(m.key).prepare(dict(m.inputs)).geometry for m in layout.members)


class DuckGeometryTests(unittest.TestCase):
    def assertPoint(self, actual, expected):
        self.assertLessEqual(math.dist(actual, expected), 1e-8)

    def test_nominal(self):
        k = solve(nominal())
        self.assertEqual(k.key, "transition.02")
        self.assertEqual([m.role for m in k.members], ["left", "middle", "right"])
        self.assertEqual([m.key for m in k.members], ["cylinder.02", "cylinder.03", "cylinder.02"])
        for m, h in zip(k.members, (700/3, 1700/3, 850/3)):
            self.assertAlmostEqual(m.inputs["H"], h)
        left, mid, right = shapes(k)
        for a in (left.angle, mid.angle, mid.lower_angle, right.angle):
            self.assertAlmostEqual(a, 18.4349488229)
        self.assertEqual(mid.rotation, 180.)
        self.assertAlmostEqual(left.low, 500/3)
        self.assertAlmostEqual(mid.low, 500.)
        self.assertAlmostEqual(right.low, 650/3)
        self.assertEqual([(j.first, j.second) for j in k.joints],
                         [("left", "middle"), ("middle", "right")])
        self.assertEqual([j.center for j in k.joints], [(200, 0, 0), (600, 300, 0)])
        for j in k.joints:
            self.assertPoint(j.normal, (3/math.sqrt(10), 1/math.sqrt(10), 0))

    def test_inner_basis_and_snapshot(self):
        data = dict(nominal(), D="196,0", basis="inner")
        k = solve(data)
        self.assertEqual(data["D"], "196,0")
        data["D"] = 123.
        self.assertEqual(k.inputs["D"], 196.)
        outer = solve(nominal())
        self.assertEqual(shapes(k), shapes(outer))
        self.assertEqual([m.pose for m in k.members], [m.pose for m in outer.members])
        for m in k.members:
            self.assertEqual((m.inputs["basis"], m.inputs["D"]), ("inner", 196.))
            with self.assertRaises(TypeError):
                m.inputs["B"] = 0.
        with self.assertRaises(TypeError):
            k.inputs["B1"] = 0.

    def test_right_handed_frames_and_free_ends(self):
        k = solve(nominal())
        for member in k.members:
            pose = member.pose
            for axis in (pose.x, pose.y, pose.z):
                self.assertAlmostEqual(math.hypot(*axis), 1.)
            a, b, c = pose.x
            d, e, f = pose.y
            self.assertPoint((b*f-c*e, c*d-a*f, a*e-b*d), pose.z)
            self.assertPoint(pose.point((0, 0, 0)), pose.origin)
        lp, mp, rp = [m.pose for m in k.members]
        left, mid, right = shapes(k)
        self.assertPoint(lp.point((0, 0, left.stock)), (0, 0, 0))
        self.assertPoint(rp.point((0, 0, right.stock)), (850, 300, 0))
        self.assertPoint(mp.z, (.8, .6, 0.))
        for pose, sign in ((lp, 1), (mp, -1), (rp, 1)):
            self.assertPoint(pose.y, (0, 0, sign))

    def test_both_rims_on_both_skins(self):
        for data in (nominal(), dict(nominal(), L1=170., L2=185., L3=480., H=450.,
                                     D=160., s=1.5, B1=0., B2=89., B3=359.9)):
            k = solve(data)
            lp, mp, rp = [m.pose for m in k.members]
            left, mid, right = shapes(k)
            for r in (data["D"]/2, data["D"]/2-data["s"]):
                for degree in range(361):
                    a = math.radians(degree)
                    x, y = r*math.cos(a), r*math.sin(a)
                    z1, z2 = mid.limits(x, y)
                    p = lp.point((x, -y, left.stock-left.height_at(x)))
                    q = rp.point((-x, -y, right.stock-right.height_at(-x)))
                    self.assertPoint(mp.point((x, y, z1)), p)
                    self.assertPoint(mp.point((x, y, z2)), q)
                    for point, joint in zip((p, q), k.joints):
                        delta = sum((v-o)*n for v, o, n in zip(point, joint.center, joint.normal))
                        self.assertAlmostEqual(delta, 0.)

    def test_seams_are_independent(self):
        k = solve(dict(nominal(), B1=0., B2=89., B3="359,9"))
        self.assertEqual([m.inputs["B"] for m in k.members], [0., 89., 359.9])
        k = solve(dict(nominal(), B2=270.))
        left, mid, _ = shapes(k)
        lp, mp, _ = [m.pose for m in k.members]
        # The left axis points backwards. Equal seam starts do not imply equal lip ends.
        def separation(fraction):
            r = left.diameter/2
            a = math.radians(left.seam_angle) + fraction*left.lap/r
            x, y = r*math.cos(a), r*math.sin(a)
            p = lp.point((x, y, left.stock-left.height_at(x)))
            u, v = mid.contact(fraction)
            q = mp.point((u, v, mid.limits(u, v)[0]))
            return math.dist(p, q)

        self.assertAlmostEqual(separation(0.), 0.)
        self.assertAlmostEqual(separation(1.), 12.64152254, places=6)

    def test_invalid_request(self):
        data = nominal()
        for key, bad in (("L3", 450.), ("L3", 449.), ("H", 0.), ("L1", -1.),
                         ("L2", True), ("s", 0.), ("L", math.inf), ("B2", "nan"),
                         ("D", -1.), ("basis", "axis"), ("B", 10.)):
            with self.subTest(key=key, value=bad), self.assertRaises(KitError) as exc:
                solve(dict(data, **{key: bad}))
            self.assertEqual(exc.exception.code, "INVALID_INPUT")
        del data["H"]
        with self.assertRaises(KitError):
            solve(data)

    def test_zero_run_with_decimal_input(self):
        data = dict(nominal(), L1="200,2", L2="250,1", L3="450,3")
        with self.assertRaisesRegex(KitError, "L3"):
            solve(data)
        self.assertGreater(solve(dict(data, L3="450,301")).members[1].pose.z[0], 0.)

    def test_adapter_errors_identify_member(self):
        for role, changes in (("left", dict(B1=360.)), ("middle", dict(B2=-1.)),
                              ("right", dict(B3=360.)), ("left", dict(L1=30., L3=680.)),
                              ("right", dict(L2=30., L3=630.))):
            with self.subTest(role=role), self.assertRaises(KitError) as exc:
                solve(dict(nominal(), **changes))
            self.assertEqual(exc.exception.role, role)
            self.assertTrue(str(exc.exception))

    def test_lip_can_hit_base_before_the_short_side(self):
        data = dict(nominal(), L1=33.5, L3=683.5)
        self.assertAlmostEqual(shapes(solve(data))[0].low, 1/6)
        with self.assertRaises(KitError) as exc:
            solve(dict(data, B1=180.))
        self.assertEqual(exc.exception.role, "left")
        self.assertIn("нахлёст", str(exc.exception))
