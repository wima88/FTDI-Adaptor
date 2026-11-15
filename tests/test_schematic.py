"""Rev 2 schematic: SWD + UART + 5 outputs + 5 inputs, one common VIO.

FT2232H channel A: ADBUS0 SWCLK, 1 SWDIO out, 2 SWDIO in, 3 IN4, 4 OUT4, 5 SWDIO_OE,
6 TGT_OE, 7 nRESET drive, ACBUS0-3 OUT0-3, ACBUS4-7 IN0-3. Channel B: UART TXD/RXD.
"""
import hashlib
import os
import unittest

from kicad import BUILD, ROOT, SCH, cli, design, footprints, net_of, refs_on

RAILS = {"+1V8", "+3V3", "+5V", "VTREF"}
SUPPLY_NETS = {"GND", "+3V3", "+5V", "+1V8", "VBUS", "VIO", "VTREF"}


def _root_hashes():
    out = {}
    for name in sorted(os.listdir(ROOT)):
        if name.endswith((".kicad_sch", ".kicad_pro")):
            with open(os.path.join(ROOT, name), "rb") as f:
                out[name] = hashlib.sha256(f.read()).hexdigest()
    return out


ROOT_HASHES_AT_IMPORT = _root_hashes()  # taken before any test generates anything

FT = {  # FT2232HL pin numbers by name (Interface_USB:FT2232HL)
    **{f"ADBUS{k}": str(16 + k + (k >= 4)) for k in range(8)},
    **{f"ACBUS{k}": str([26, 27, 28, 29, 30, 32, 33, 34][k]) for k in range(8)},
    **{f"BDBUS{k}": str([38, 39, 40, 41, 43, 44, 45, 46][k]) for k in range(8)},
    **{f"BCBUS{k}": str([48, 52, 53, 54, 55, 57, 58, 59][k]) for k in range(8)},
    "VREGIN": "50", "VREGOUT": "49", "VPHY": "4", "VPLL": "9",
    "EECS": "63", "EECLK": "62", "EEDATA": "61",
}
VCCIO = ["20", "31", "42", "56"]
VCORE = ["12", "37", "64"]
CHANNEL_A = {
    "ADBUS0": "SWCLK_I", "ADBUS1": "SWDIO_DO", "ADBUS2": "SWDIO_DI", "ADBUS3": "IN4_I",
    "ADBUS4": "OUT4_I", "ADBUS5": "SWDIO_OE", "ADBUS6": "TGT_OE", "ADBUS7": "NRST_DRV",
    "ACBUS0": "OUT0_I", "ACBUS1": "OUT1_I", "ACBUS2": "OUT2_I", "ACBUS3": "OUT3_I",
    "ACBUS4": "IN0_I", "ACBUS5": "IN1_I", "ACBUS6": "IN2_I", "ACBUS7": "IN3_I",
}
# SN74LVC1T45DBV: 1 VCCA, 2 GND, 3 A, 4 B, 5 DIR, 6 VCCB.   74LVC1G08: 1 A, 2 B, 3 GND, 4 Y, 5 VCC.
# 2N7002: 1 G, 2 S, 3 D.


def unconnected(ref, pin):
    n = net_of(ref, pin)
    return n is None or n.startswith("unconnected-")


def between(ref, a, b):
    """Two-pin part `ref` joins nets a and b (either orientation)."""
    return {net_of(ref, "1"), net_of(ref, "2")} == {a, b}


class Rev2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nets, cls.values = design()

    def shifter(self, ref, a, b, dir_net):
        self.assertEqual(self.values[ref], "SN74LVC1T45DBV", ref)
        self.assertEqual(net_of(ref, "1"), "+3V3", ref)    # VCCA: FTDI side
        self.assertEqual(net_of(ref, "6"), "VIO", ref)     # VCCB: target side, common VIO
        self.assertEqual(net_of(ref, "2"), "GND", ref)
        self.assertEqual(net_of(ref, "3"), a, ref)
        self.assertEqual(net_of(ref, "4"), b, ref)
        self.assertEqual(net_of(ref, "5"), dir_net, ref)

    def and_gate(self, ref, a, b, y):
        self.assertEqual(self.values[ref], "74LVC1G08", ref)
        self.assertEqual([net_of(ref, p) for p in "1245"], [a, b, y, "+3V3"], ref)
        self.assertEqual(net_of(ref, "3"), "GND", ref)


# ---------------------------------------------------------------- unchanged from rev 1
class PowerUsbTest(Rev2Test):
    def test_usb_power_path(self):
        self.assertEqual(net_of("J1", "A4"), "VBUS")
        f1 = {net_of("F1", "1"), net_of("F1", "2")}
        fb1 = {net_of("FB1", "1"), net_of("FB1", "2")}
        self.assertIn("VBUS", f1)
        self.assertIn("+5V", fb1)
        self.assertEqual(len(f1 & fb1), 1, "F1 and FB1 must be in series")
        self.assertEqual(net_of("U3", "2"), "+3V3")
        self.assertEqual(net_of("U4", "2"), "+1V8")
        self.assertEqual(self.values["U3"], "AMS1117-3.3")
        self.assertEqual(self.values["U4"], "AMS1117-1.8")

    def test_ldo_tantalum_output_caps(self):
        for rail in ("+3V3", "+1V8"):
            tants = [r for r in refs_on(rail) if self.values.get(r) == "22uF tantalum"]
            self.assertEqual(len(tants), 1, rail)
            self.assertEqual(net_of(tants[0], "1"), rail)
            self.assertEqual(net_of(tants[0], "2"), "GND")

    def test_cc_pulldowns_and_esd(self):
        for r, cc in (("R3", "A5"), ("R4", "B5")):
            self.assertTrue(between(r, net_of("J1", cc), "GND"), r)
        self.assertEqual(net_of("U5", "1"), "USB_D_P")
        self.assertEqual(net_of("U5", "3"), "USB_D_N")
        self.assertEqual(net_of("U1", "8"), "FT_D_P")
        self.assertEqual(net_of("U1", "7"), "FT_D_N")


class FtdiSupportTest(Rev2Test):
    def test_ftdi_supplies(self):
        self.assertEqual(net_of("U1", FT["VREGIN"]), "+3V3")
        for p in VCCIO:
            self.assertEqual(net_of("U1", p), "+3V3")
        core = net_of("U1", FT["VREGOUT"])
        for p in VCORE:
            self.assertEqual(net_of("U1", p), core)
        self.assertEqual(self.values["R2"], "12k 1%")

    def test_eeprom(self):
        self.assertEqual(self.values["U2"], "93LC56B")
        self.assertEqual(net_of("U2", "1"), net_of("U1", FT["EECS"]))
        self.assertEqual(net_of("U2", "3"), net_of("U1", FT["EEDATA"]))


class FootprintTest(Rev2Test):
    """Same passive sizes as rev 1 (and the parts in stock): caps and 10k/2.2k 0603, other R 0805."""
    C0603 = "Capacitor_SMD:C_0603_1608Metric_Pad1.08x0.95mm_HandSolder"
    R0603 = "Resistor_SMD:R_0603_1608Metric_Pad0.98x0.95mm_HandSolder"
    R0805 = "Resistor_SMD:R_0805_2012Metric"

    def test_passive_footprints(self):
        fps = footprints()
        for ref, fp in fps.items():
            if ref.startswith("C") and self.values[ref] != "22uF tantalum":
                self.assertEqual(fp, self.C0603, ref)
            elif ref.startswith("R"):
                self.assertEqual(fp, self.R0603 if self.values[ref] in ("10k", "2.2k") else self.R0805, ref)


# ---------------------------------------------------------------- rev 2
class ChannelMapTest(Rev2Test):
    def test_channel_a_map(self):
        for pin, net in CHANNEL_A.items():
            self.assertEqual(net_of("U1", FT[pin]), net, pin)

    def test_channel_b_uart(self):
        self.assertEqual(net_of("U1", FT["BDBUS0"]), "UART_TXD")
        self.assertEqual(net_of("U1", FT["BDBUS1"]), "UART_RXD")
        for k in range(2, 8):
            self.assertTrue(unconnected("U1", FT[f"BDBUS{k}"]), f"BDBUS{k}")
        for k in range(8):
            self.assertTrue(unconnected("U1", FT[f"BCBUS{k}"]), f"BCBUS{k}")

    def test_tgt_oe_pulled_low(self):
        self.assertTrue(between("R1", "TGT_OE", "GND"))
        self.assertEqual(self.values["R1"], "2.2k")

    def test_uart_mode_outputs_are_harmless(self):
        # Until a program takes channel A it is a UART: ADBUS0 TXD, ADBUS2 RTS#, ADBUS4 DTR# are
        # push-pull outputs idling HIGH. None may reach the target or fight another driver.
        self.assertEqual(refs_on("SWCLK_I"), {"U1", "U300"})         # gated by TGT_OE
        self.assertEqual(refs_on("SWDIO_DI"), {"U1", "R307"})        # 1k, not straight onto U311.A
        self.assertEqual(refs_on("OUT4_I"), {"U1", "U104"})          # gated by TGT_OE
        self.assertEqual(net_of("U1", FT["ADBUS7"]), "NRST_DRV")     # RI#: an input in UART mode


class OutputTest(Rev2Test):
    def test_output_chain(self):
        for n in range(5):
            self.and_gate(f"U{100 + n}", f"OUT{n}_I", "TGT_OE", f"OUT{n}_G")
            self.shifter(f"U{200 + n}", f"OUT{n}_G", f"OUT{n}_B", "+3V3")      # DIR high: A -> B
            self.assertTrue(between(f"R{100 + n}", f"OUT{n}_B", f"OUT{n}"), n)
            self.assertEqual(self.values[f"R{100 + n}"], "220")
            self.assertTrue(between(f"R{200 + n}", f"OUT{n}", "GND"), n)        # weak pull-down
            self.assertEqual(self.values[f"R{200 + n}"], "100k")
            led = net_of(f"D{100 + n}", "2")
            self.assertTrue(between(f"R{400 + n}", f"OUT{n}_G", led), n)
            self.assertEqual(net_of(f"D{100 + n}", "1"), "GND")


class InputTest(Rev2Test):
    def test_input_chain(self):
        for n in range(5):
            self.assertTrue(between(f"R{110 + n}", f"IN{n}", f"IN{n}_B"), n)
            self.assertEqual(self.values[f"R{110 + n}"], "220")
            self.shifter(f"U{210 + n}", f"IN{n}_A", f"IN{n}_B", "GND")         # DIR low: B -> A
            self.assertTrue(between(f"R{120 + n}", f"IN{n}_I", f"IN{n}_A"), n)  # FTDI-side 1k
            self.assertEqual(self.values[f"R{120 + n}"], "1k")
            self.assertTrue(between(f"R{210 + n}", f"IN{n}", "GND"), n)        # open input reads 0
            self.assertEqual(self.values[f"R{210 + n}"], "100k")
            led = net_of(f"D{110 + n}", "2")
            self.assertTrue(between(f"R{410 + n}", f"IN{n}_A", led), n)
            self.assertEqual(net_of(f"D{110 + n}", "1"), "GND")


class DebugTest(Rev2Test):
    def test_swclk(self):
        self.and_gate("U300", "SWCLK_I", "TGT_OE", "SWCLK_G")
        self.shifter("U310", "SWCLK_G", "SWCLK_B", "+3V3")
        self.assertTrue(between("R300", "SWCLK_B", "SWCLK"))

    def test_swdio(self):
        # FTDI resistor trick on the 3.3 V side, one shifter whose direction OpenOCD sets (SWDIO_OE)
        self.assertTrue(between("R304", "SWDIO_DO", "SWDIO_A"))
        self.assertEqual(self.values["R304"], "1k")
        self.assertTrue(between("R307", "SWDIO_DI", "SWDIO_A"))   # read path, 1k
        self.assertTrue(between("R308", "SWDIO", "VIO"))          # pull-up
        self.assertEqual(self.values["R308"], "100k")
        self.and_gate("U301", "SWDIO_OE", "TGT_OE", "SWDIO_DIR")   # disabled -> DIR low -> input
        self.shifter("U311", "SWDIO_A", "SWDIO_B", "SWDIO_DIR")
        self.assertTrue(between("R301", "SWDIO_B", "SWDIO"))

    def test_nreset_open_drain(self):
        self.assertEqual(self.values["Q1"], "2N7002")
        self.assertEqual([net_of("Q1", p) for p in "123"], ["NRST_DRV", "GND", "NRESET"])
        self.assertTrue(between("R306", "NRST_DRV", "GND"))         # off at power-up
        self.assertEqual(refs_on("NRESET"), {"Q1", "J2", "J6", "J7"})           # never driven high

    def test_uart(self):
        self.shifter("U312", "UART_TXD", "TX_B", "+3V3")
        self.assertTrue(between("R302", "TX_B", "UART_TX"))
        self.assertTrue(between("R303", "UART_RX", "RX_B"))
        self.shifter("U313", "UART_RXD", "RX_B", "GND")
        self.assertTrue(between("R305", "UART_RX", "VIO"))         # idle-high pull-up
        self.assertEqual(self.values["R305"], "100k")


class VioTest(Rev2Test):
    def test_selector(self):
        # checkerboard 2x4: rows 1V8 / 3V3 / 5V / TGT; pins 2,3,6,7 = VIO
        self.assertEqual([net_of("J5", p) for p in "1458"], ["+1V8", "+3V3", "+5V", "VTREF"])
        self.assertEqual({net_of("J5", p) for p in "2367"}, {"VIO"})

    def test_no_shunt_position_shorts_sources(self):
        pairs = [("1", "2"), ("3", "4"), ("5", "6"), ("7", "8"),
                 ("1", "3"), ("3", "5"), ("5", "7"), ("2", "4"), ("4", "6"), ("6", "8")]
        for a, b in pairs:
            self.assertLessEqual(len({net_of("J5", a), net_of("J5", b)} & RAILS), 1, (a, b))

    def test_vio_bleed_and_led(self):
        self.assertTrue(between("R500", "VIO", "GND"))
        self.assertEqual(self.values["R500"], "10k")
        # U500: VCCA = A = DIR = VIO (A -> B), VCCB = +3V3 drives D2 at 3.3 V
        self.assertEqual([net_of("U500", p) for p in "123456"], ["VIO", "GND", "VIO", "VIO_OK", "VIO", "+3V3"])
        self.assertTrue(between("R501", "VIO_OK", net_of("D2", "2")))
        self.assertEqual(net_of("D2", "1"), "GND")


class ConnectorTest(Rev2Test):
    def test_jlink_20pin(self):
        # J-Link 20-pin: VCOM TX on 5 (to target RX), VCOM RX on 17 (from target TX)
        want = {"1": "VTREF", "5": "UART_TX", "7": "SWDIO", "9": "SWCLK", "15": "NRESET", "17": "UART_RX"}
        for p, n in want.items():
            self.assertEqual(net_of("J2", p), n, p)
        for p in range(4, 21, 2):
            self.assertEqual(net_of("J2", str(p)), "GND", p)
        for p in ("2", "3", "11", "13", "19"):
            self.assertTrue(unconnected("J2", p), p)

    def test_cortex_10pin(self):
        # J6 1.27 mm and J7 2.54 mm: Cortex 10-pin with UART on 7/8 (universal J-Link adapter)
        want = {"1": "VTREF", "2": "SWDIO", "3": "GND", "4": "SWCLK", "5": "GND", "7": "UART_RX",
                "8": "UART_TX", "9": "GND", "10": "NRESET"}
        for ref, fp in (("J6", "P1.27mm"), ("J7", "P2.54mm")):
            for p, n in want.items():
                self.assertEqual(net_of(ref, p), n, (ref, p))
            self.assertTrue(unconnected(ref, "6"), ref)

    def test_io_header(self):
        for n in range(5):
            self.assertEqual(net_of("J3", str(2 * n + 1)), f"OUT{n}")
            self.assertEqual(net_of("J3", str(2 * n + 11)), f"IN{n}")
        for p in range(2, 21, 2):
            self.assertEqual(net_of("J3", str(p)), "GND", p)

    def test_no_ftdi_pin_reaches_a_connector_directly(self):
        for name, nodes in self.nets.items():
            if name in SUPPLY_NETS:
                continue
            refs = {r for r, _ in nodes}
            self.assertFalse("U1" in refs and refs & {"J2", "J3", "J6", "J7"}, name)

    def test_every_target_signal_has_a_series_resistor(self):
        for n in ["SWCLK", "SWDIO", "UART_TX", "UART_RX"] + [f"OUT{k}" for k in range(5)] + [f"IN{k}" for k in range(5)]:
            series = [r for r in refs_on(n) if r.startswith("R") and self.values[r] == "220"]
            self.assertEqual(len(series), 1, n)

    def test_notes_present(self):
        import glob
        text = ""
        for path in glob.glob(os.path.join(os.path.dirname(SCH), "*.kicad_sch")):
            with open(path, encoding="utf-8") as f:
                text += f.read()
        for phrase in ("ONE SHUNT ONLY", "93LC56B", "PROFILE 1", "PROFILE 2", "SWDIO_OE", "TGT_OE"):
            self.assertIn(phrase, text)


class RootUntouchedTest(unittest.TestCase):
    def test_suite_leaves_root_untouched(self):
        self.assertTrue(os.path.abspath(SCH).startswith(os.path.abspath(BUILD)), SCH)
        design()
        cli("sch", "erc", "-o", os.path.join(BUILD, "erc_probe.rpt"), SCH)
        self.assertEqual(_root_hashes(), ROOT_HASHES_AT_IMPORT)

    def test_root_schematic_matches_generator(self):
        design()
        for name, digest in ROOT_HASHES_AT_IMPORT.items():
            if name.endswith(".kicad_sch"):
                with open(os.path.join(os.path.dirname(SCH), name), "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest(), digest,
                                     f"{name} is stale: run tools/run.ps1 sch")


class ErcTest(unittest.TestCase):
    def test_erc_clean(self):
        design()
        r = cli("sch", "erc", "--severity-error", "--exit-code-violations",
                "-o", BUILD + "/erc.rpt", SCH)
        with open(BUILD + "/erc.rpt", encoding="utf-8") as f:
            report = f.read()
        self.assertEqual(r.returncode, 0, report[-3000:])


if __name__ == "__main__":
    unittest.main()
