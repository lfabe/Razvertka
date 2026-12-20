import math
import unittest

from razvertka.catalog import application_catalog, prepare_inputs


DEFAULT = dict(A=60, H=400, s=2, L=6, h=23, T=24, ending="smooth")


class SharpConeTests(unittest.TestCase):
    def setUp(self):
        self.element = application_catalog().get("cone.01")

    def test_stop_measured_from_outer_end_and_no_tip_flat(self):
        for style, quarter, end in (("straight", 6, 6), ("oblique", 1.5, 0), ("smooth", .9375, 0)):
            p = self.element.prepare(dict(DEFAULT, ending=style)).geometry
            self.assertAlmostEqual(p.stop, 377)
            self.assertAlmostEqual(p.apex_z, 399)
            self.assertAlmostEqual(p.shell.R(p.apex_z)-p.shell.radial_step(), 0)
            self.assertAlmostEqual(p.width(371), quarter)
            self.assertAlmostEqual(p.width(p.stop), end)
            self.assertEqual(p.width(p.stop+1), 0)
            self.assertEqual(p.width(0), 6)

    def test_bad_input_before_document(self):
        for changes in (dict(A=180), dict(A=0), dict(h=1), dict(T=377),
                        dict(T=0), dict(L=math.inf), dict(ending="wrong"), dict(h=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.element.prepare(dict(DEFAULT, **changes))
        with self.assertRaises(ValueError):
            prepare_inputs(self.element, DEFAULT, True)

    def test_curve_error_rejected_before_creating_document(self):
        with self.assertRaisesRegex(ValueError, "допуск кромки"):
            self.element.prepare(dict(DEFAULT, A=120, h=15, L=21))

    def test_dxf_units_and_no_overwrite(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from razvertka.elements.cone_01.export import write_dxf
        from razvertka.elements.cone_01.blank import outline, Arc
        edges = outline(self.element.prepare(DEFAULT).geometry)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"cone.dxf"
            write_dxf(path, edges)
            text = path.read_text("ascii")
            self.assertIn("$INSUNITS\n70\n4\n", text)
            self.assertEqual(text.count("\nARC\n"), sum(isinstance(e, Arc) for e in edges))
            self.assertEqual(text.count("\nLINE\n"), len(edges)-text.count("\nARC\n"))
            self.assertTrue(text.endswith("0\nEOF\n"))
            # DXF arcs always run counterclockwise. Reconstruct both endpoints
            # from file values, including the reversed inner and relief arcs.
            import cmath
            lines = text.splitlines()
            entities = []
            for code, value in zip(lines[::2], lines[1::2]):
                if code == "0":
                    if value in ("ARC", "LINE"):
                        entities.append({})
                elif entities and code in ("10", "20", "11", "21", "40", "50", "51"):
                    entities[-1][code] = float(value)
            for edge, obj in zip(edges, entities):
                point = complex(obj["10"], obj["20"])
                if isinstance(edge, Arc):
                    start, end = [point+cmath.rect(obj["40"], math.radians(obj[key])) for key in ("50", "51")]
                    sweep = math.radians((obj["51"]-obj["50"]) % 360)
                    self.assertAlmostEqual(sweep, abs(edge.sweep))
                    if edge.sweep < 0:
                        start, end = end, start
                else:
                    start, end = point, complex(obj["11"], obj["21"])
                self.assertLess(max(abs(start-edge.start), abs(end-edge.end)), 1e-8)
            with self.assertRaises(FileExistsError):
                write_dxf(path, edges)

    def test_measured_v24_external_rims(self):
        from razvertka.elements.cone_01.blank import outline, Arc
        arcs = [e for e in outline(self.element.prepare(DEFAULT).geometry) if isinstance(e, Arc)]
        for edge, radius, length in zip(arcs, (463.612266, 485.487227, 446.356107, 468.231068,
                                              32.908965, 11.034004, 50.165124),
                                        (1241.52817, 112.5475, 103.47597, 6.02228, .03207, 2.55794, 11.62947)):
            self.assertAlmostEqual(edge.radius, radius, delta=.00001)
            self.assertAlmostEqual(abs(edge.radius*edge.sweep), length, delta=.00001)

    def test_manual_seam_shift_and_neutral_layer_are_not_ignored(self):
        from types import SimpleNamespace as NS
        from razvertka.elements.cone_01.solid import _check_basis
        body = NS(UnfoldType=0, BendCoefficient=.5)
        shell = NS(origin=0., radius=232.67)
        _check_basis(shell, body)
        shell.origin = math.radians(.1)
        with self.assertRaisesRegex(RuntimeError, "кромк"):
            _check_basis(shell, body)
        shell.origin = 0.
        body.BendCoefficient = .4
        with self.assertRaisesRegex(RuntimeError, "0,50"):
            _check_basis(shell, body)

    def test_fit_detects_actual_runout_instead_of_saved(self):
        from razvertka.elements.cone_01.solid import _fit
        from razvertka.elements.cone_02.reader import Shell
        for style in ("smooth", "oblique", "straight"):
            p = self.element.prepare(dict(DEFAULT, ending=style, T=28)).geometry
            shell = Shell(p.base/2, p.stop, p.thickness, p.angle/2)
            points = [(z, p.width(z)) for z in range(378)]
            fit = _fit(points, shell, 400, DEFAULT)
            self.assertEqual(fit.ending, style)
            self.assertAlmostEqual(fit.runout, p.runout)
            points[35] = (35, 7.)
            with self.assertRaises(ValueError):
                _fit(points, shell, 400, DEFAULT)

    def test_outline(self):
        from razvertka.elements.cone_01.blank import outline, Arc
        for style in ("straight", "oblique", "smooth"):
            p = self.element.prepare(dict(DEFAULT, ending=style)).geometry
            edges = outline(p)
            for first, second in zip(edges, edges[1:]+edges[:1]):
                self.assertLess(abs(first.end-second.start), 1e-7)
                self.assertGreater(abs(first.end-first.start), 1e-9)
            arcs = [e for e in edges if isinstance(e, Arc)]
            self.assertAlmostEqual(arcs[0].radius, 463.612266, places=5)
            self.assertAlmostEqual(arcs[-1].radius, math.sqrt(3))
            self.assertAlmostEqual(arcs[-1].sweep, -math.pi)
            self.assertGreater(arcs[3].sweep*arcs[3].radius, 6)
