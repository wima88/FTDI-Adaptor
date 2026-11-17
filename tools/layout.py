"""Rev 2 board placement.

Coordinates in mm, origin at the board's top-left corner, KiCad Y-down.
Rotation in degrees (KiCad: positive = counter-clockwise). A 4th tuple item "B" puts the
part on the bottom side.

Left: the USB / FTDI / power core, copied from the hand-placed rev 1 board (same refs).
Bottom-left: VIO selector.
The cell grid below is the original generator layout. The real board (tools/hand_placed.py, which
overrides it) runs one row per signal from the FTDI to the connectors: SWD/UART rows on top, then
OUT0-4 and IN0-4. Right edge: J2 J-Link 20-pin, J3 IO header. Top edge: J6 Cortex 10-pin 1.27 mm.
"""
BOARD_W, BOARD_H = 90.4, 94.0   # <= 100 x 100: JLCPCB base price (width as hand-trimmed)

# ref -> (x, y, rot[, "B"])
PLACEMENT = {
    "H1": (4, 4, 0), "H2": (BOARD_W - 4, 4, 0), "H3": (4, BOARD_H - 4, 0), "H4": (BOARD_W - 4, BOARD_H - 4, 0),
    # --- core, from rev1/usb_gpio_board.kicad_pcb (routed, DRC clean) -----------------------
    "J1": (4.6, 22.0, -90), "U1": (29.025, 23.05, 0), "U2": (29.9, 10.25, 90), "U3": (15.7, 41.0, -90),
    "U4": (24.65, 41.0, -90), "U5": (13.1875, 22.5, 180), "Y1": (13.0, 10.1, -90), "F1": (13.1, 30.25, -90),
    "FB1": (12.25, 34.2, 180), "FB2": (26.7125, 20.85, 180, "B"), "FB3": (18.8, 28.875, 180),
    "D1": (11.15, 52.8, 0),
    "R1": (31.25, 22.4, 180, "B"), "R2": (17.75, 19.65, 180), "R3": (5.15, 21.05, 180, "B"),
    "R4": (5.15, 23.15, 180, "B"), "R5": (14.85, 52.8, 180), "R6": (18.25, 21.6, 0), "R7": (18.25, 23.6, 0),
    "R8": (21.35, 27.9375, 90), "R9": (33.7, 14.0125, 90), "R10": (35.4, 14.0, 90),
    "C1": (11.1, 29.8, -90), "C2": (10.9, 38.85, -90), "C3": (9.15, 38.85, -90), "C4": (15.6275, 47.55, 0),
    "C5": (11.85, 47.55, -90), "C6": (7.4, 38.85, -90), "C7": (25.6, 47.5, 0), "C8": (21.95, 47.5125, -90),
    "C9": (17.7, 13.1, 180), "C10": (17.7, 14.65, 180), "C11": (23.8, 14.4125, 90),
    "C12": (31.3125, 20.75, 180, "B"), "C13": (26.6, 25.2, 0, "B"), "C14": (25.4, 14.4125, 90),
    "C15": (26.6, 23.6, 0, "B"), "C16": (8.15, 47.55, -90), "C17": (10.05, 47.55, -90),
    "C18": (29.9875, 3.7, 0), "C19": (18.15, 32.0625, -90), "C20": (29.95, 5.4, 0), "C21": (17.7, 17.9, 180),
    "C22": (17.7, 16.3, 180), "C23": (18.85, 25.575, 0), "C24": (18.85, 27.125, 0), "C25": (30.0375, 2.05, 0),
    # --- connectors (origin = pin 1) -----------------------------------------------------------
    "J2": (89.0, 14.0, 0),   # J-Link 20-pin keyed IDC box header
    "J3": (88.0, 45.0, 0),   # IO 2x10
    "J5": (12.0, 58.0, 0),   # VIO selector 2x4
    "J6": (55.46, 85.635, 90),  # Cortex 10-pin 1.27 mm THT pin header (origin = pin 1)
    # --- VIO block --------------------------------------------------------------------------------
    "R500": (20.5, 57.5, 0), "C500": (20.5, 59.8, 0), "C501": (20.5, 62.1, 0),
    "R501": (26.0, 57.5, 0), "D2": (26.0, 59.8, 0),
    "R502": (31.5, 57.5, 0), "D3": (31.5, 59.8, 0),
}

CELL_X0, CELL_PITCH = 41.0, 6.6
ROW_Y0 = {"A": 3.0, "B": 26.0, "C": 53.0}

# Cell stacks: (ref, y offset of the part centre from the cell top). SOT-23 parts get 3.4 mm,
# 0805/0603 passives 2.3 mm - the spacing proven on the rev 1 board.
OUT_CELL = [("C{300}", 1.0), ("U{100}", 4.4), ("C{100}", 7.8), ("U{200}", 11.2), ("C{200}", 14.6),
            ("R{100}", 17.0), ("R{200}", 19.3), ("R{400}", 21.6), ("D{100}", 23.9)]
IN_CELL = [("C{110}", 1.0), ("U{210}", 4.4), ("C{210}", 7.8), ("R{110}", 10.2), ("R{210}", 12.5),
           ("R{410}", 14.8), ("D{110}", 17.1)]
DEBUG_CELLS = [  # (label, [(ref, dy)])
    ("SWCLK", [("C320", 1.0), ("U300", 4.4), ("C330", 7.8), ("U310", 11.2), ("C340", 14.6), ("R300", 17.0)]),
    ("SWDIO", [("C321", 1.0), ("U301", 4.4), ("C331", 7.8), ("U311", 11.2), ("C341", 14.6), ("R301", 17.0),
               ("R304", 19.3)]),
    ("TX", [("C332", 7.8), ("U312", 11.2), ("C342", 14.6), ("R302", 17.0)]),
    ("RX", [("C333", 7.8), ("U313", 11.2), ("C343", 14.6), ("R303", 17.0), ("R305", 19.3)]),
    ("RST", [("Q1", 11.2), ("R306", 14.6)]),
]

# Silkscreen cell labels (text, x, y) - filled in below
CELL_LABELS = []


def cell_x(k):
    return CELL_X0 + k * CELL_PITCH


for _k, (_label, _stack) in enumerate(DEBUG_CELLS):
    for _ref, _dy in _stack:
        PLACEMENT[_ref] = (round(cell_x(_k), 3), round(ROW_Y0["A"] + _dy, 3), 0)
    CELL_LABELS.append((_label, cell_x(_k), ROW_Y0["A"] + 21.4))
for _n in range(5):
    for _row, _stack, _name in (("B", OUT_CELL, "OUT"), ("C", IN_CELL, "IN")):
        for _tmpl, _dy in _stack:
            _kind, _base = _tmpl[0], int(_tmpl[2:-1])
            PLACEMENT[f"{_kind}{_base + _n}"] = (round(cell_x(_n), 3), round(ROW_Y0[_row] + _dy, 3), 0)
        _bottom = (25.6 if _name == "OUT" else 18.8)
        CELL_LABELS.append((f"{_name}{_n}", cell_x(_n), ROW_Y0[_row] + _bottom))

# The board has since been hand-arranged in KiCad: its real positions (tools/hand_placed.py,
# exported from the board) override everything above, so a regenerated board matches it.
from hand_placed import HAND_CELL_LABELS, HAND_PLACED  # noqa: E402

PLACEMENT.update(HAND_PLACED)
CELL_LABELS = list(HAND_CELL_LABELS)

# Anything not placed above is packed per schematic sheet into these regions (x0, y0, x1, y1).
PACK_REGIONS = {}
PACK_GAP = 0.6

# Silkscreen legend (text, x, y, size)
LEGEND = [
    ("VIO: 1V8 / 3V3 / 5V / TGT", 25.0, 69.0, 1.0),
    ("ONE SHUNT ONLY", 25.0, 70.8, 1.0),
    ("J-Link: 5 TX  17 RX", 77.0, 6.0, 1.0),
    ("J3: 1-9 OUT0-4", 77.0, 72.0, 0.9),
    ("11-19 IN0-4  even GND", 77.0, 73.6, 0.9),
    ("USB DEBUG/IO rev2  SWD UART 5in/5out", 50.0, 76.3, 1.0),
    ("J6 Cortex 1.27", 58.0, 91.6, 0.9),
]
VIO_ROWS = [("1V8", 0.0), ("3V3", 2.54), ("5V", 5.08), ("TGT", 7.62)]  # silkscreen left of J5 rows
