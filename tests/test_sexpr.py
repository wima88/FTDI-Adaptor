import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import sexpr  # noqa: E402
import symlib  # noqa: E402


class SexprTest(unittest.TestCase):
    def test_roundtrip(self):
        tree = sexpr.parse('(a "b c" (d 1.5))')
        self.assertEqual(sexpr.parse(sexpr.dump(tree)), tree)
        self.assertIsInstance(tree[1], sexpr.QStr)

    def test_multiline_string_escaped(self):
        out = sexpr.dump(["text", sexpr.QStr('a\nb "q"'), ["x", 1]])
        self.assertNotIn("\nb", out)
        self.assertEqual(sexpr.parse(out)[1], 'a\nb "q"')


class SymlibTest(unittest.TestCase):
    def test_load_ft2232hl_pins(self):
        names = symlib.pin_names(symlib.load_symbol("Interface_USB", "FT2232HL"))
        for n in ("ADBUS0", "ACBUS7", "BDBUS7", "VREGIN"):
            self.assertIn(n, names)

    def test_pin_transform(self):
        pins = symlib.pin_positions(symlib.load_symbol("Device", "R"), (100, 100), 0, None)
        self.assertAlmostEqual(pins["1"][0], 100, places=2)
        self.assertAlmostEqual(pins["1"][1], 96.19, places=2)
        self.assertAlmostEqual(pins["2"][1], 103.81, places=2)

    def test_rot90_transform(self):
        pins = symlib.pin_positions(symlib.load_symbol("Device", "R"), (100, 100), 90, None)
        self.assertEqual(sorted(round(p[0], 2) for p in pins.values()), [96.19, 103.81])
        self.assertTrue(all(abs(p[1] - 100) < 0.01 for p in pins.values()))
        self.assertAlmostEqual(pins["1"][0], 96.19, places=2)

    def test_extends_resolved(self):
        sym = symlib.load_symbol("Regulator_Linear", "AMS1117-3.3")
        self.assertEqual(sym[1], "Regulator_Linear:AMS1117-3.3")
        self.assertIn("VI", symlib.pin_names(sym))


if __name__ == "__main__":
    unittest.main()
