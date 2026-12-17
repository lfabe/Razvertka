"""Control cases A–E for the cone macro, without a KOMPAS session."""
from pathlib import Path
import subprocess
import sys
import unittest

from cone_dialog import parse_dimensions


MACRO = Path(__file__).resolve().parents[1] / "ruled_lap_v24.py"


class BaselineTests(unittest.TestCase):
    def test_cli_reference_cases(self):
        cases = (
            ("A", "300 80 400 2 6", 0, "6.000 мм"),
            ("B", "500 120 600 1,5 12", 0, "12.000 мм"),
            ("D", "300 80 400 2 32", 2, "задайте нахлёст меньше"),
            ("E", "80 80 400 2 6", 2, "Большой диаметр должен быть больше малого"),
        )
        for case, dimensions, code, message in cases:
            with self.subTest(case=case):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", str(MACRO),
                     "--dry-run", "--dimensions", *dimensions.split()],
                    capture_output=True, encoding="utf-8", timeout=15,
                )
                self.assertEqual(result.returncode, code, result.stderr or result.stdout)
                if code == 0:
                    self.assertIn(message, result.stdout)
                    self.assertIn("Дуги в эскизах: 4", result.stdout.splitlines())
                else:
                    self.assertIn(message, result.stderr)

        # The CLI uses outer diameters. Case C exercises the dialog's input path.
        with self.subTest(case="C"):
            p = parse_dimensions("200 80 80 2,4 6".split(), inner=True)
            self.assertEqual((p.bottom, p.top), (206, 86))
