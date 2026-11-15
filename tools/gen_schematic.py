"""Generate the rev 2 USB debug/IO board schematic (root + sub-sheets).

Rev 2 = FT2232H with
  channel A (MPSSE): SWD (SWCLK, SWDIO, nRESET) + 5 outputs + 5 inputs + TGT_OE
  channel B (UART):  TX / RX
all target-facing signals at one common VIO (1.8 / 3.3 / 5 V / target VTref).

Usage: python tools/gen_schematic.py [project_dir]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from schgen import Sheet, write_root  # noqa: E402

TITLE = "USB Debug/IO Board rev2 - SWD + UART + 5 in / 5 out, common VIO"

FP_R = "Resistor_SMD:R_0805_2012Metric"
FP_R_SMALL = "Resistor_SMD:R_0603_1608Metric_Pad0.98x0.95mm_HandSolder"
SMALL_R_VALUES = ("10k", "2.2k")  # same split as rev 1 (and the parts in stock)
FP_C = "Capacitor_SMD:C_0603_1608Metric_Pad1.08x0.95mm_HandSolder"
FP_L = "Inductor_SMD:L_0805_2012Metric"
FP_LED = "LED_SMD:LED_0805_2012Metric"
FP_SOT223 = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
FP_TANT = "Capacitor_Tantalum_SMD:CP_EIA-3528-21_Kemet-B_HandSolder"
FP_SOT23 = "Package_TO_SOT_SMD:SOT-23"
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"
FP_SOT23_6 = "Package_TO_SOT_SMD:SOT-23-6"

GATE = "74xGxx:74LVC1G08"
SHIFT = "Logic_LevelTranslator:SN74LVC1T45DBV"


def g(v):
    """Snap to the 2.54 mm schematic grid."""
    return round(v / 2.54) * 2.54


def at(x, y):
    return (g(x), g(y))


class Refs:
    """Allocator for references not fixed by the design."""

    def __init__(self):
        self.next = {"R": 5, "C": 1, "FB": 2}

    def __call__(self, prefix):
        n = self.next[prefix]
        self.next[prefix] += 1
        return f"{prefix}{n}"


def two_pin(sheet, lib_id, ref, value, fp, xy, a, b):
    sheet.place(lib_id, ref, value, fp, at(*xy), 0, {"1": a, "2": b})


def res(sheet, ref, value, xy, a, b):
    two_pin(sheet, "Device:R", ref, value, FP_R_SMALL if value in SMALL_R_VALUES else FP_R, xy, a, b)


def cap(sheet, ref, value, xy, a, b="GND", fp=FP_C):
    two_pin(sheet, "Device:C", ref, value, fp, xy, a, b)


def led(sheet, rref, dref, xy, src, name):
    """Indicator: src -> 1k -> LED -> GND."""
    res(sheet, rref, "1k", xy, src, f"{name}_LED")
    two_pin(sheet, "Device:LED", dref, "Green", FP_LED, (xy[0] + 20, xy[1]), "GND", f"{name}_LED")


def and_gate(sheet, ref, cref, xy, a, b, y):
    """74LVC1G08 on +3V3 with its decoupling cap to the left."""
    cap(sheet, cref, "100nF", (xy[0] - 55, xy[1]), "+3V3")
    sheet.place(GATE, ref, "74LVC1G08", FP_SOT23_5, at(*xy), 0,
                {"1": a, "2": b, "4": y, "VCC": "+3V3", "GND": "GND"})


def shifter(sheet, ref, ca, cb, xy, a, b, dir_net):
    """SN74LVC1T45: A side +3V3 (FTDI), B side VIO (target). DIR high = A->B, low = B->A."""
    cap(sheet, ca, "100nF", (xy[0] - 48, xy[1]), "+3V3")
    sheet.place(SHIFT, ref, "SN74LVC1T45DBV", FP_SOT23_6, at(*xy), 0,
                {"VCCA": "+3V3", "GND": "GND", "A": a, "B": b, "DIR": dir_net, "VCCB": "VIO"})
    cap(sheet, cb, "100nF", (xy[0] + 30, xy[1]), "VIO")


# ---------------------------------------------------------------- power / USB (rev 1 circuit)
def power_usb(refs):
    s = Sheet("power_usb", "Power and USB-C", 2)
    s.place("Connector:USB_C_Receptacle_USB2.0_16P", "J1", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
            at(50, 100), 0,
            {"VBUS": "VBUS", "GND": "GND", "SHIELD": "GND", "CC1": "CC1", "CC2": "CC2",
             "D+": "USB_D_P", "D-": "USB_D_N"}, nc=("SBU1", "SBU2"))
    res(s, "R3", "5.1k", (100, 150), "CC1", "GND")
    res(s, "R4", "5.1k", (112, 150), "CC2", "GND")
    s.place("Power_Protection:USBLC6-2SC6", "U5", "USBLC6-2SC6", FP_SOT23_6, at(120, 90), 0,
            {"I/O1": "USB_D_P", "I/O2": "USB_D_N", "GND": "GND", "VBUS": "VBUS"})
    two_pin(s, "Device:Polyfuse", "F1", "500mA hold", "Fuse:Fuse_1206_3216Metric", (170, 60), "VBUS", "VBUS_F")
    two_pin(s, "Device:FerriteBead_Small", "FB1", "600R@100MHz 1A", FP_L, (195, 60), "VBUS_F", "+5V")
    cap(s, refs("C"), "10nF", (225, 60), "VBUS")
    cap(s, refs("C"), "4.7uF", (245, 60), "+5V")
    for i, (ref, val, vout) in enumerate((("U3", "AMS1117-3.3", "+3V3"), ("U4", "AMS1117-1.8", "+1V8"))):
        y = 120 + i * 60
        s.place(f"Regulator_Linear:{val}", ref, val, FP_SOT223, at(260, y), 0,
                {"VI": "+5V", "VO": vout, "GND": "GND"})
        cap(s, refs("C"), "10uF", (225, y), "+5V")
        # AMS1117 needs output-cap ESR for stability: tantalum, not ceramic
        two_pin(s, "Device:C_Polarized", refs("C"), "22uF tantalum", FP_TANT, (295, y), vout, "GND")
        cap(s, refs("C"), "100nF", (307, y), vout)
    res(s, refs("R"), "1k", (340, 120), "+3V3", "PWR_LED")
    two_pin(s, "Device:LED", "D1", "Green", FP_LED, (340, 140), "GND", "PWR_LED")
    for i, net in enumerate(("VBUS", "GND", "+5V")):
        s.flag(net, at(160 + i * 15, 230))
    s.note("SHORT-CIRCUIT BUDGET: every target-facing line has a 220R series resistor, so a short\n"
           "to GND is ~21 mA at 5V. All 14 driven lines shorted at 5V = ~300 mA + board ~100 mA,\n"
           "inside the 500 mA USB budget (F1 polyfuse 500 mA hold).\n"
           "VIO = 1V8 is fed by U4; worst case 14 x 8 mA = ~110 mA, ~0.4 W.\n"
           "AMS1117 STABILITY: output cap must be 22uF TANTALUM (ESR ~0.3-2R), not ceramic.", at(30, 245))
    return s


# ---------------------------------------------------------------- FTDI
CHANNEL_A = {
    "ADBUS0": "SWCLK_I", "ADBUS1": "SWDIO_DO", "ADBUS2": "SWDIO_DI", "ADBUS3": "IN4_I",
    "ADBUS4": "OUT4_I", "ADBUS5": "SWDIO_OE", "ADBUS6": "TGT_OE", "ADBUS7": "NRST_DRV",
    "ACBUS0": "OUT0_I", "ACBUS1": "OUT1_I", "ACBUS2": "OUT2_I", "ACBUS3": "OUT3_I",
    "ACBUS4": "IN0_I", "ACBUS5": "IN1_I", "ACBUS6": "IN2_I", "ACBUS7": "IN3_I",
}


def ftdi(refs):
    s = Sheet("ftdi", "FT2232H USB interface", 3)
    nets = {
        "VREGIN": "+3V3", "VREGOUT": "VCORE", "VCORE": "VCORE", "VCCIO": "+3V3",
        "VPHY": "VPHY", "VPLL": "VPLL", "GND": "GND", "AGND": "GND", "TEST": "GND",
        "OSCI": "XTAL_I", "OSCO": "XTAL_O", "REF": "FT_REF", "DM": "FT_D_N", "DP": "FT_D_P",
        "~{RESET}": "FT_RESET", "EECS": "EE_CS", "EECLK": "EE_CLK", "EEDATA": "EE_DATA",
        "BDBUS0": "UART_TXD", "BDBUS1": "UART_RXD",
        **CHANNEL_A,
    }
    nc = [f"BDBUS{k}" for k in range(2, 8)] + [f"BCBUS{k}" for k in range(8)] + ["~{SUSPEND}", "~{PWREN}"]
    s.place("Interface_USB:FT2232HL", "U1", "FT2232HL", "Package_QFP:LQFP-64_10x10mm_P0.5mm",
            at(210, 140), 0, nets, nc)

    # USB data series resistors (FTDI Mini Module reference)
    res(s, refs("R"), "10R", (60, 40), "USB_D_N", "FT_D_N")
    res(s, refs("R"), "10R", (72, 40), "USB_D_P", "FT_D_P")
    res(s, refs("R"), "10k", (90, 40), "+3V3", "FT_RESET")
    res(s, "R2", "12k 1%", (120, 40), "FT_REF", "GND")
    two_pin(s, "Device:Crystal", "Y1", "12MHz", "Crystal:Crystal_SMD_HC49-SD", (50, 90), "XTAL_I", "XTAL_O")
    cap(s, refs("C"), "27pF", (65, 90), "XTAL_I")
    cap(s, refs("C"), "27pF", (77, 90), "XTAL_O")
    cap(s, refs("C"), "4.7uF", (40, 140), "VCORE")
    for i in range(4):
        cap(s, refs("C"), "100nF", (52 + i * 12, 140), "VCORE")
    cap(s, refs("C"), "100nF", (40, 175), "+3V3")  # VREGIN
    for i in range(4):
        cap(s, refs("C"), "100nF", (52 + i * 12, 175), "+3V3")  # VCCIO
    for i, net in enumerate(("VPHY", "VPLL")):
        x = 40 + i * 45
        two_pin(s, "Device:FerriteBead_Small", refs("FB"), "600R@100MHz", FP_L, (x, 210), "+3V3", net)
        cap(s, refs("C"), "4.7uF", (x + 12, 210), net)
        cap(s, refs("C"), "100nF", (x + 24, 210), net)
        s.flag(net, at(x, 230))
    s.place("Memory_EEPROM:93LCxxB", "U2", "93LC56B", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", at(340, 60), 0,
            {"CS": "EE_CS", "SCLK": "EE_CLK", "DI": "EE_DATA", "DO": "EE_DO", "VCC": "+3V3", "GND": "GND"})
    res(s, refs("R"), "2.2k", (370, 60), "EE_DO", "EE_DATA")
    res(s, refs("R"), "10k", (382, 60), "+3V3", "EE_DATA")
    cap(s, refs("C"), "100nF", (394, 60), "+3V3")
    # TGT_OE pull-down: FTDI pins are inputs with ~75k pull-ups until configured. 2.2k (not 10k)
    # keeps it well under VIL even against the strongest internal pull-up.
    res(s, "R1", "2.2k", (330, 140), "TGT_OE", "GND")
    s.note("CHANNEL A (MPSSE)            CHANNEL B (UART, ttyUSB)\n"
           "ADBUS0 SWCLK                 BDBUS0 TXD -> UART_TX\n"
           "ADBUS1 SWDIO out (via 1k)    BDBUS1 RXD <- UART_RX\n"
           "ADBUS2 SWDIO in (via 1k R307: RTS# output in UART mode)\n"
           "ADBUS3 IN4      (input only: JTAG TMS, unused in SWD)\n"
           "ADBUS4 OUT4     (DTR# idles HIGH in UART mode - harmless, gated by TGT_OE)\n"
           "ADBUS5 SWDIO_OE (high = board drives SWDIO)\n"
           "ADBUS6 TGT_OE   (high = outputs/SWD enabled; R1 holds it low)\n"
           "ADBUS7 nRESET   (high = pull target reset low, Q1; RI# = input in UART mode)\n"
           "ACBUS0-3 OUT0-3     ACBUS4-7 IN0-3 (via 1k R120-R124)", at(300, 160))
    s.note("EEPROM MUST be 93LC56B (16-bit organisation) - 93LC56A will not work with FTDI.\n"
           "Blank EEPROM is fine: both channels default to UART, VID:PID 0403:6010.\n"
           "Support circuit follows FTDI FT2232H Mini Module (DS FT_000114, fig. 5.1).", at(240, 245))
    return s


# ---------------------------------------------------------------- SWD + UART
def debug():
    s = Sheet("debug", "SWD, nRESET and UART", 4)
    x0, ys = 60, (40, 95, 150, 205)
    # SWCLK: gated by TGT_OE, out only
    y = ys[0]
    and_gate(s, "U300", "C320", (x0 + 30, y), "SWCLK_I", "TGT_OE", "SWCLK_G")
    shifter(s, "U310", "C330", "C340", (x0 + 110, y), "SWCLK_G", "SWCLK_B", "+3V3")
    res(s, "R300", "220", (x0 + 175, y), "SWCLK_B", "SWCLK")
    # SWDIO: ADBUS1 -1k-> node <- ADBUS2 reads it; one shifter whose direction OpenOCD sets
    y = ys[1]
    res(s, "R304", "1k", (x0 - 45, y + 25), "SWDIO_DO", "SWDIO_A")
    # ADBUS2 is RTS# (push-pull output) while channel A is still in UART mode: 1k stops it
    # fighting U311.A. It is only ever read (MPSSE TDO), so the resistor costs nothing.
    res(s, "R307", "1k", (x0 - 45, y + 45), "SWDIO_DI", "SWDIO_A")
    and_gate(s, "U301", "C321", (x0 + 30, y), "SWDIO_OE", "TGT_OE", "SWDIO_DIR")
    shifter(s, "U311", "C331", "C341", (x0 + 110, y), "SWDIO_A", "SWDIO_B", "SWDIO_DIR")
    res(s, "R301", "220", (x0 + 175, y), "SWDIO_B", "SWDIO")
    res(s, "R308", "100k", (x0 + 195, y), "SWDIO", "VIO")  # SWDIO idles high, U311.B never floats
    # UART TX: always enabled (idle high), so a plain serial terminal works without TGT_OE
    y = ys[2]
    shifter(s, "U312", "C332", "C342", (x0 + 110, y), "UART_TXD", "TX_B", "+3V3")
    res(s, "R302", "220", (x0 + 175, y), "TX_B", "UART_TX")
    # UART RX: target -> board, pulled up to VIO so an open line idles high
    y = ys[3]
    shifter(s, "U313", "C333", "C343", (x0 + 110, y), "UART_RXD", "RX_B", "GND")
    res(s, "R303", "220", (x0 + 175, y), "UART_RX", "RX_B")
    res(s, "R305", "100k", (x0 + 195, y), "UART_RX", "VIO")
    # nRESET: open drain, can only pull low
    s.place("Transistor_FET:2N7002", "Q1", "2N7002", FP_SOT23, at(x0 + 280, 60), 0,
            {"G": "NRST_DRV", "S": "GND", "D": "NRESET"})
    res(s, "R306", "10k", (x0 + 250, 75), "NRST_DRV", "GND")
    s.note("SWD (OpenOCD ftdi driver, channel 0):\n"
           "  ftdi layout_init 0x0000 0x0ff3   ; all low; ADBUS0,1,4-7 + ACBUS0-3 outputs\n"
           "  ftdi layout_signal SWD_EN -data 0\n"
           "  ftdi layout_signal SWDIO_OE -data 0x0020   ; ADBUS5\n"
           "  ftdi layout_signal nSRST -ndata 0x0080     ; ADBUS7 high = reset asserted\n"
           "  reset_config srst_only srst_push_pull     ; FTDI pin drives the Q1 gate\n"
           "  ftdi layout_signal TGT_OE -data 0x0040     ; drive high after init\n"
           "SWDIO: ADBUS1 drives the 3.3 V node through R304 1k, ADBUS2 reads it through R307 1k.\n"
           "  SWDIO_OE high -> U311 A->B (board drives); low -> B->A (U311 drives the node, reads target).\n"
           "  SWDIO_DIR = SWDIO_OE AND TGT_OE, so SWDIO is an input whenever TGT_OE is low.\n"
           "nRESET: Q1 open drain, never drives high (target keeps its own pull-up). Driven from ADBUS7\n"
           "  (RI#, an input in UART mode) so DTR# can never hold the target in reset; R306 keeps it off.\n"
           "UART TX is NOT gated by TGT_OE: it idles high and drives the target RX whenever VIO is present.",
           at(30, 235), size=1.27)
    return s


# ---------------------------------------------------------------- IO
def outputs():
    s = Sheet("outputs", "Outputs OUT0-OUT4", 5)
    for n in range(5):
        x0, y = 60, 35 + n * 42
        and_gate(s, f"U{100 + n}", f"C{300 + n}", (x0 + 30, y), f"OUT{n}_I", "TGT_OE", f"OUT{n}_G")
        shifter(s, f"U{200 + n}", f"C{100 + n}", f"C{200 + n}", (x0 + 110, y), f"OUT{n}_G", f"OUT{n}_B", "+3V3")
        res(s, f"R{100 + n}", "220", (x0 + 175, y), f"OUT{n}_B", f"OUT{n}")
        res(s, f"R{200 + n}", "100k", (x0 + 195, y), f"OUT{n}", "GND")
        led(s, f"R{400 + n}", f"D{100 + n}", (x0 + 230, y), f"OUT{n}_G", f"OUT{n}")
    s.note("PER OUTPUT: OUTn_I (FTDI) AND TGT_OE -> SN74LVC1T45 (A 3.3V, B = VIO, DIR high = A->B)\n"
           "-> 220R -> J3. LOW from power-up until host software raises TGT_OE.\n"
           "100k pull-down holds the pin low when VIO is absent (shifter Ioff/Hi-Z).\n"
           "LED shows the COMMANDED (gated) state from the 3.3V side.", at(30, 250), size=1.27)
    return s


def inputs():
    s = Sheet("inputs", "Inputs IN0-IN4", 6)
    for n in range(5):
        x0, y = 60, 35 + n * 42
        res(s, f"R{110 + n}", "220", (x0 + 175, y), f"IN{n}", f"IN{n}_B")
        res(s, f"R{210 + n}", "100k", (x0 + 195, y), f"IN{n}", "GND")
        shifter(s, f"U{210 + n}", f"C{110 + n}", f"C{210 + n}", (x0 + 110, y), f"IN{n}_A", f"IN{n}_B", "GND")
        # 1k between shifter and FTDI: no contention if the FTDI pin is ever left as an output
        res(s, f"R{120 + n}", "1k", (x0 + 45, y), f"IN{n}_I", f"IN{n}_A")
        led(s, f"R{410 + n}", f"D{110 + n}", (x0 + 20, y + 15), f"IN{n}_A", f"IN{n}")
    s.note("PER INPUT: J3 -> 220R -> SN74LVC1T45 (DIR low = B->A, B = VIO) -> 1k -> FTDI INn_I.\n"
           "Threshold follows VIO. 100k pull-down: an unconnected input reads 0.\n"
           "Inputs are never driven by the board, so they are safe at power-up.\n"
           "LED shows the level the FTDI reads.", at(30, 250), size=1.27)
    return s


# ---------------------------------------------------------------- VIO + connectors + notes
def vio_connectors():
    s = Sheet("vio_connectors", "VIO selector and connectors", 7)
    s.place("Connector_Generic:Conn_02x04_Odd_Even", "J5", "VIO 1V8/3V3/5V/TGT",
            "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical", at(60, 60), 0,
            # checkerboard: every adjacent pin pair is source-to-VIO, so a shunt fitted
            # horizontally OR vertically selects exactly one source and never shorts two
            {"1": "+1V8", "4": "+3V3", "5": "+5V", "8": "VTREF", "2": "VIO", "3": "VIO", "6": "VIO", "7": "VIO"},
            stubs={"1": 10.16, "5": 10.16, "4": 10.16, "8": 10.16})
    s.flag("VIO", at(95, 80))
    res(s, "R500", "10k", (110, 60), "VIO", "GND")
    cap(s, "C500", "4.7uF", (125, 60), "VIO")
    cap(s, "C501", "100nF", (137, 60), "VIO")
    # VIO indicator: U500 (spare 1T45, A side on VIO, B side on +3V3) re-drives VIO at 3.3 V, so D2
    # lights at any VIO 1.65-5.5 V (the green LED will not light from 1.8 V). No VIO -> Hi-Z, dark.
    cap(s, "C502", "100nF", (125, 100), "VIO")
    s.place(SHIFT, "U500", "SN74LVC1T45DBV", FP_SOT23_6, at(160, 100), 0,
            {"VCCA": "VIO", "GND": "GND", "A": "VIO", "B": "VIO_OK", "DIR": "VIO", "VCCB": "+3V3"})
    cap(s, "C503", "100nF", (190, 100), "+3V3")
    led(s, "R501", "D2", (155, 60), "VIO_OK", "VIO")
    led(s, "R502", "D3", (195, 60), "TGT_OE", "EN")
    jlink = {"1": "VTREF", "5": "UART_TX", "7": "SWDIO", "9": "SWCLK", "15": "NRESET", "17": "UART_RX",
             **{str(p): "GND" for p in range(4, 21, 2)}}
    s.place("Connector_Generic:Conn_02x10_Odd_Even", "J2", "J-Link 20-pin",
            "Connector_IDC:IDC-Header_2x10_P2.54mm_Vertical", at(60, 150), 0, jlink, nc=("2", "3", "11", "13", "19"))
    io = {**{str(2 * n + 1): f"OUT{n}" for n in range(5)}, **{str(2 * n + 11): f"IN{n}" for n in range(5)},
          **{str(p): "GND" for p in range(2, 21, 2)}}
    s.place("Connector_Generic:Conn_02x10_Odd_Even", "J3", "IO 2x10",
            "Connector_PinHeader_2.54mm:PinHeader_2x10_P2.54mm_Vertical", at(150, 150), 0, io)
    # Cortex 10-pin, as on the universal J-Link adapter's 10-pin outputs (UART via its JL.TX/JL.RX
    # jumpers: 7 = from target TX, 8 = to target RX). Pin 6 SWO not used. J6 1.27 mm THT, J7 2.54 mm.
    cortex = {"1": "VTREF", "2": "SWDIO", "3": "GND", "4": "SWCLK", "5": "GND", "7": "UART_RX",
              "8": "UART_TX", "9": "GND", "10": "NRESET"}
    s.place("Connector_Generic:Conn_02x05_Odd_Even", "J6", "Cortex 10-pin 1.27mm",
            "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical", at(240, 150), 0, cortex, nc=("6",))
    s.place("Connector_Generic:Conn_02x05_Odd_Even", "J7", "Cortex 10-pin 2.54mm",
            "Connector_IDC:IDC-Header_2x05_P2.54mm_Vertical", at(330, 150), 0, cortex, nc=("6",))
    for i in range(4):
        s.place("Mechanical:MountingHole", f"H{i + 1}", "M3", "MountingHole:MountingHole_3.2mm_M3",
                at(30 + i * 15, 220), 0)
    s.note("J5 VIO SELECT - ONE SHUNT ONLY: row 1 (1-2) = 1.8V, row 2 (3-4) = 3.3V,\n"
           "row 3 (5-6) = 5V, row 4 (7-8) = TGT (VTref from J2 pin 1).\n"
           "Checkerboarded (1=1V8, 4=3V3, 5=5V, 8=VTREF; 2,3,6,7 = VIO): a shunt fitted vertically\n"
           "still selects only one source. Two shunts CAN short two rails (not prevented).\n"
           "No shunt: R500 pulls VIO to 0V, all shifters Hi-Z (Ioff). D2 lit = VIO present (U500).\n"
           "D3 lit = TGT_OE high (outputs and SWD enabled).", at(110, 30), size=1.27)
    s.note("J2 = J-Link 20-pin (keyed IDC box header). 1 VTref, 5 UART_TX (J-Link VCOM TX position),\n"
           "7 SWDIO, 9 SWCLK, 15 nRESET, 17 UART_RX (J-Link VCOM RX position), even pins GND.\n"
           "The universal J-Link / Tag-Connect adapter plugs straight in: its JL.TX/JL.RX jumpers\n"
           "bring the UART out on Cortex pins 8 (to target RX) and 7 (from target TX).\n"
           "J3 = IO: odd pins 1-9 OUT0-4, 11-19 IN0-4, even pins GND.\n"
           "J6 (1.27 mm) / J7 (2.54 mm) = Cortex 10-pin, same pinout as the adapter's 10-pin outputs:\n"
           "1 VTref, 2 SWDIO, 4 SWCLK, 7 UART_RX (from target TX), 8 UART_TX (to target RX), 10 nRESET,\n"
           "3/5/9 GND, 6 SWO n/c. J2/J6/J7 are in parallel - connect ONE target at a time.", at(30, 195), size=1.27)
    return s


NOTES = (
    "PROFILES (same hardware, chosen by which program opens FTDI channel A)\n"
    "  PROFILE 1 - SWD + UART + IO: OpenOCD owns channel A. IO through OpenOCD's Tcl port\n"
    "              (ftdi set_signal / get_signal), a few ms per change.\n"
    "  PROFILE 2 - IO + UART:       pyftdi owns channel A (MPSSE GPIO), SWD idle (SWDIO input).\n"
    "  UART is channel B (/dev/ttyUSBx) in both profiles.\n\n"
    "DECIDED BEHAVIOUR\n"
    "- Outputs and SWCLK are LOW, SWDIO is an input and nRESET is released from power-up until\n"
    "  host software raises TGT_OE (R1 pull-down, FTDI pins are inputs until configured).\n"
    "- Host order: set output levels and SWDIO_OE first, then raise TGT_OE.\n"
    "- UART TX idles high and is not gated by TGT_OE.\n"
    "- Inputs read 0 when unconnected (100k pull-downs).\n"
    "- Host disconnect / crash: outputs keep their last state (no watchdog).\n\n"
    "USER WARNINGS\n"
    "- One common VIO for every target signal: 5V on a 3.3V-only target will damage it.\n"
    "- Prefer TGT (VTref) so the board follows the target supply.\n"
    "- With VIO from the board and the target unpowered, TX/outputs can back-power the target\n"
    "  through its pin diodes (limited by the 220R series resistors).\n\n"
    "DESIGN CALLS (check when reviewing)\n"
    "- FT2232H, not FT4232H (cost): SWD and IO share channel A, hence the two profiles.\n"
    "- SN74LVC1T45 for every line (1.65-5.5V both sides, Ioff); 74LVC1G08 gates on TGT_OE.\n"
    "- SWDIO via the FTDI resistor trick on the 3.3V side + one shifter with OpenOCD SWDIO_OE.\n"
    "- nRESET open drain via 2N7002 (Q1), never drives high.\n"
    "- J-Link 20-pin connector so the existing J-Link/Tag-Connect adapter plugs in.\n"
    "- Rev 1's 16 outputs and per-channel voltage jumpers are dropped.\n"
    "- EEPROM 93LC56B; AMS1117 LDOs with 22uF tantalum; parts reused from the rev 1 stock.")


def notes_sheet():
    s = Sheet("notes", "Design notes", 8)
    s.note(NOTES, at(30, 30), size=1.6)
    return s


def build_sheets():
    refs = Refs()
    return [power_usb(refs), ftdi(refs), debug(), outputs(), inputs(), vio_connectors(), notes_sheet()]


def main(out_dir="."):
    sheets = build_sheets()
    for s in sheets:
        s.write(os.path.join(out_dir, s.name + ".kicad_sch"))
    write_root(os.path.join(out_dir, "usb_gpio_board.kicad_sch"), TITLE, sheets)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
