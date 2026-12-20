"""Feasibility checks only. The production catalog must not use a cut-off tip."""
from dataclasses import replace
import math
import unittest

from probes.v24.apex import ApexStudy, assess_flat, taper_curves


class ApexTests(unittest.TestCase):
    def test_reference_and_stop_are_different_sections(self):
        p = ApexStudy()
        self.assertAlmostEqual(p.base, 465.34431696683833)
        self.assertAlmostEqual(p.tip, 2*math.sqrt(3))
        self.assertAlmostEqual(p.tip_neutral_radius, math.sqrt(3))
        self.assertAlmostEqual(p.apex_z, 399.)
        self.assertAlmostEqual(p.minimum, 21.874960973678956)
        self.assertAlmostEqual(p.stop, 377.01923788646684)
        self.assertAlmostEqual(p.shell.R(p.apex_z), p.shell.radial_step())
        self.assertAlmostEqual(p.shell.R(p.stop), 15.)
        self.assertLess(p.tip, p.minimum)
        self.assertEqual(p.width(p.height), 0.)

    def test_ramp_is_smooth_and_never_inverts(self):
        p = ApexStudy()
        self.assertEqual(p.width(0), 6)
        self.assertEqual(p.width(p.stop-p.runout), 6)
        self.assertAlmostEqual(p.width(p.stop-p.runout/2), 3.)
        self.assertEqual(p.width(p.stop), 0.)
        for z in (p.stop-p.runout, p.stop):
            self.assertLess(abs(p.width(z+1e-5)-p.width(z-1e-5)), 1e-8)
        widths = [p.width(p.height*i/1000) for i in range(1001)]
        self.assertEqual(widths, sorted(widths, reverse=True))

    def test_reject_impossible_conditions(self):
        for kw in (dict(angle=0), dict(angle=180), dict(height=0), dict(thickness=0),
                   dict(lap=0), dict(stop_diameter=21), dict(stop_diameter=480),
                   dict(runout=0), dict(runout=400), dict(lap=12), dict(runout=math.nan)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                replace(ApexStudy(), **kw)

    def test_projected_width_along_cut(self):
        for p in (ApexStudy(), ApexStudy(angle=45, height=280, thickness=1.5, lap=4,
                                          runout=18, stop_diameter=24)):
            shell = p.shell
            b = shell.k/shell.s
            rho = (shell.top/2 + .5*shell.thickness*math.cos(math.radians(p.angle/2)))/b
            prev = None
            curves = list(taper_curves(p, rho))
            # Only three spans. Splitting at the zero-width contact caused
            # the sheet cut in v24 to reject the sketch.
            self.assertEqual(len(curves), 3)
            self.assertLess(abs(curves[0][0][0]), rho)
            self.assertGreater(abs(curves[-1][0][-1]), rho+shell.s*shell.height)
            for poles, weights in curves:
                self.assertGreater(min(weights), 0)
                if prev is not None:
                    self.assertAlmostEqual(abs(poles[0]-prev), 0, places=7)
                prev = poles[-1]
                n = len(weights)-1
                for i in range(41):
                    t = i/40
                    coeff = [math.comb(n,j)*t**j*(1-t)**(n-j)*w for j,w in enumerate(weights)]
                    pt = sum(c*x for c,x in zip(coeff, poles))/sum(coeff)
                    z = shell.height-(abs(pt)-rho)/shell.s
                    if 0 <= z <= shell.height:
                        width = math.atan2(pt.imag, pt.real)*shell.R(z)/b
                        self.assertAlmostEqual(width, p.width(z), delta=.0001)

    def test_flag_cannot_replace_measurement(self):
        self.assertFalse(assess_flat(True, False, [0., 2.], 2.))
        self.assertFalse(assess_flat(True, True, [0., 28.053598], 2.))
        self.assertFalse(assess_flat(True, True, [0., 1., 2.], 2.))
        self.assertTrue(assess_flat(True, True, [3., 5., 5.], 2.))
