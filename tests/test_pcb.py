import json
import os
import subprocess
import unittest

from kicad import BUILD, KICAD, ROOT, SCHDIR, cli, design

import sexpr  # noqa: E402  (path set up by kicad)

GEN = os.path.join(ROOT, "tools", "gen_pcb.py")
KPY = os.path.join(KICAD, "bin", "python.exe")
TESTDIR = os.path.join(BUILD, "pcbtest")  # tests never touch the real (hand-routed) board
PCB = os.path.join(TESTDIR, "usb_gpio_board.kicad_pcb")
PRO = os.path.join(TESTDIR, "usb_gpio_board.kicad_pro")
POWER_NETS = ("GND", "+5V", "+3V3", "+1V8", "VBUS", "VBUS_F", "VCORE", "VPHY", "VPLL", "VIO")
USB_NETS = ("USB_D_P", "USB_D_N", "FT_D_P", "FT_D_N")

_state = {}


def board():
    """Generate schematic + PCB once; return the parsed .kicad_pcb tree."""
    if "pcb" not in _state:
        design()
        r = subprocess.run([KPY, GEN, TESTDIR, "--force", "--sch", SCHDIR], cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)
        with open(PCB, encoding="utf-8") as f:
            _state["pcb"] = sexpr.parse(f.read())
    return _state["pcb"]


class PcbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcb = board()

    def footprints(self):
        out = {}
        for fp in sexpr.find_all(self.pcb, "footprint"):
            ref = next(p[2] for p in sexpr.find_all(fp, "property") if p[1] == "Reference")
            out[ref] = fp
        return out

    def test_drc_clean(self):
        report = os.path.join(BUILD, "drc.json")
        cli("pcb", "drc", "--schematic-parity", "--format", "json", "--severity-error", "-o", report, PCB)
        with open(report, encoding="utf-8") as f:
            drc = json.load(f)
        errors = [v for v in drc["violations"] if v["severity"] == "error"]
        self.assertEqual(errors, [], json.dumps(errors[:10], indent=1))
        self.assertEqual(drc.get("schematic_parity", []), [])

    def test_board_size(self):
        xs, ys = [], []
        for shape in sexpr.find_all(self.pcb, "gr_rect") + sexpr.find_all(self.pcb, "gr_line"):
            if sexpr.find(shape, "layer")[1] == "Edge.Cuts":
                for key in ("start", "end"):
                    pt = sexpr.find(shape, key)
                    xs.append(float(pt[1]))
                    ys.append(float(pt[2]))
        self.assertTrue(xs, "no board outline")
        self.assertLessEqual(max(xs) - min(xs), 100)
        self.assertLessEqual(max(ys) - min(ys), 100)

    def test_mount_holes(self):
        holes = [fp for fp in sexpr.find_all(self.pcb, "footprint") if fp[1].endswith("MountingHole_3.2mm_M3")]
        self.assertEqual(len(holes), 4)

    def test_every_symbol_has_footprint(self):
        _, values = design()
        self.assertEqual(set(self.footprints()), set(values))

    def test_power_netclass(self):
        with open(PRO, encoding="utf-8") as f:
            pro = json.load(f)
        classes = {c["name"]: c for c in pro["net_settings"]["classes"]}
        self.assertGreaterEqual(classes["Power"]["track_width"], 0.5)
        patterns = {p["pattern"]: p["netclass"] for p in pro["net_settings"]["netclass_patterns"]}
        for net in POWER_NETS:
            self.assertEqual(patterns.get(net), "Power", net)

    def test_usb_diff_pair_netclass(self):
        with open(PRO, encoding="utf-8") as f:
            pro = json.load(f)
        usb = {c["name"]: c for c in pro["net_settings"]["classes"]}["USB"]
        # ~90 ohm differential, edge-coupled CPWG on 1.6 mm FR4 with the pours' 0.3 mm clearance
        self.assertEqual((usb["diff_pair_width"], usb["diff_pair_gap"], usb["track_width"]), (0.6, 0.15, 0.6))
        patterns = {p["pattern"]: p["netclass"] for p in pro["net_settings"]["netclass_patterns"]}
        for net in USB_NETS:
            self.assertEqual(patterns.get(net), "USB", net)

    def test_rules_only_leaves_board_alone(self):
        d = os.path.join(BUILD, "rulestest")
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, "usb_gpio_board.kicad_pcb")
        with open(PCB, encoding="utf-8") as f, open(target, "w", encoding="utf-8") as g:
            g.write(f.read() + "\n# hand routing marker\n")
        with open(os.path.join(ROOT, "usb_gpio_board.kicad_pro"), encoding="utf-8") as f:
            pro = json.load(f)
        pro["net_settings"]["classes"] = [c for c in pro["net_settings"]["classes"] if c["name"] != "USB"]
        pro["user_marker"] = 1  # unrelated settings KiCad wrote must survive
        with open(os.path.join(d, "usb_gpio_board.kicad_pro"), "w", encoding="utf-8") as f:
            json.dump(pro, f)
        r = subprocess.run([KPY, GEN, d, "--rules-only"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(target, encoding="utf-8") as f:
            self.assertIn("# hand routing marker", f.read())
        with open(os.path.join(d, "usb_gpio_board.kicad_pro"), encoding="utf-8") as f:
            out = json.load(f)
        self.assertIn("USB", [c["name"] for c in out["net_settings"]["classes"]])
        self.assertEqual(out["user_marker"], 1)

    def test_gnd_pour_both_layers(self):
        layers = set()
        for zone in sexpr.find_all(self.pcb, "zone"):
            if sexpr.find(zone, "net")[1] == "GND":  # KiCad 10: (net "GND")
                layers.add(sexpr.find(zone, "layer")[1])
        self.assertEqual(layers, {"F.Cu", "B.Cu"})

    def test_refuses_to_overwrite_routed_board(self):
        routed = os.path.join(BUILD, "routedtest")
        os.makedirs(routed, exist_ok=True)
        with open(PCB, encoding="utf-8") as f:
            text = f.read()
        seg = '\t(segment (start 10 10) (end 20 10) (width 0.2) (layer "F.Cu") (net "GND"))\n'
        with open(os.path.join(routed, "usb_gpio_board.kicad_pcb"), "w", encoding="utf-8") as f:
            f.write(text.rstrip()[:-1] + seg + ")\n")
        r = subprocess.run([KPY, GEN, routed, "--sch", SCHDIR], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("routed", (r.stdout + r.stderr).lower())
        with open(os.path.join(routed, "usb_gpio_board.kicad_pcb"), encoding="utf-8") as f:
            self.assertIn("(segment (start 10 10)", f.read())

    def test_refuses_to_overwrite_existing_unrouted_board(self):
        placed = os.path.join(BUILD, "placedtest")
        os.makedirs(placed, exist_ok=True)
        target = os.path.join(placed, "usb_gpio_board.kicad_pcb")
        with open(PCB, encoding="utf-8") as f, open(target, "w", encoding="utf-8") as g:
            g.write(f.read() + "\n# hand placement marker\n")
        r = subprocess.run([KPY, GEN, placed, "--sch", SCHDIR], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        with open(target, encoding="utf-8") as f:
            self.assertIn("# hand placement marker", f.read())

    def test_jumper_silkscreen(self):
        texts = " ".join(t[1] for t in sexpr.find_all(self.pcb, "gr_text"))
        self.assertIn("ONE SHUNT ONLY", texts)
        for word in ("1V8", "3V3", "5V", "TGT", "J-Link", "OUT", "IN"):
            self.assertIn(word, texts)

    def test_core_block_matches_rev1_board(self):
        """USB / FTDI / power parts sit exactly where they were hand-placed on rev 1."""
        rev1 = os.path.join(ROOT, "..", "rev1", "usb_gpio_board.kicad_pcb")
        with open(rev1, encoding="utf-8") as f:
            old = {}
            for fp in sexpr.find_all(sexpr.parse(f.read()), "footprint"):
                ref = next(p[2] for p in sexpr.find_all(fp, "property") if p[1] == "Reference")
                old[ref] = fp
        new = self.footprints()
        core = ["J1", "U1", "U2", "U3", "U4", "U5", "Y1", "F1", "D1"] + [f"FB{i}" for i in (1, 2, 3)]             + [f"R{i}" for i in range(1, 11)] + [f"C{i}" for i in range(1, 26)]
        for ref in core:
            a, b = sexpr.find(old[ref], "at"), sexpr.find(new[ref], "at")
            self.assertAlmostEqual(float(a[1]), float(b[1]), 3, ref)
            self.assertAlmostEqual(float(a[2]), float(b[2]), 3, ref)
            self.assertAlmostEqual(float(a[3]) % 360 if len(a) > 3 else 0, float(b[3]) % 360 if len(b) > 3 else 0, 3, ref)
            self.assertEqual(sexpr.find(old[ref], "layer")[1], sexpr.find(new[ref], "layer")[1], ref)

    def test_connectors_on_right_edge(self):
        fps = self.footprints()
        for ref in ("J2", "J3"):
            self.assertGreater(float(sexpr.find(fps[ref], "at")[1]), 80, ref)

if __name__ == "__main__":
    unittest.main()
