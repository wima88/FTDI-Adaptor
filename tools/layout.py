"""Board placement: explicit positions, the 16 channel cells, and pack regions.

Coordinates in mm, origin at the board's top-left corner, KiCad Y-down.
Rotation in degrees (KiCad: positive = counter-clockwise).
"""
BOARD_W, BOARD_H = 100.0, 90.0

# ref -> (x, y, rot)
PLACEMENT = {
    "H1": (4, 4, 0), "H2": (BOARD_W - 4, 4, 0), "H3": (4, BOARD_H - 4, 0), "H4": (BOARD_W - 4, BOARD_H - 4, 0),
    "J1": (4.6, 22, 270),          # USB-C, mouth on the left edge
    "U5": (13.5, 22, 0),           # USBLC6 next to the connector
    "U1": (24.5, 24, 0),           # FT2232HL
    "Y1": (24.5, 36, 0),           # 12 MHz crystal under the FTDI
    "U2": (8.5, 47, 0),            # 93LC56B
    "U3": (8.5, 61, 0),            # AMS1117-3.3
    "U4": (8.5, 74, 0),            # AMS1117-1.8
    "J2": (94.5, 25, 0),           # 2x16 output header on the right edge
}

# Channel cells: 8 columns x 2 rows between the FTDI area and J2.
CELL_X0, CELL_PITCH = 41.0, 6.6
CELL_ROWS_Y0 = (3.0, 47.0)
# (ref base, ref letter, y offset of the part centre from the cell top)
CELL = [
    (300, "C", 1.0), (100, "U", 4.4), (100, "C", 7.8), (200, "U", 11.2), (200, "C", 14.6),
    (300, "R", 16.9), (100, "J", 22.6), (400, "R", 28.4), (100, "D", 30.6), (100, "R", 32.8), (200, "R", 35.0),
]
JUMPER_X_OFFSET = -1.28  # header origin is pin 1; centre the courtyard in the cell


def cell_origin(n):
    col, row = n % 8, n // 8
    return CELL_X0 + col * CELL_PITCH, CELL_ROWS_Y0[row]


for _n in range(16):
    _cx, _y0 = cell_origin(_n)
    for _base, _kind, _dy in CELL:
        _ref = f"{_kind}{_base + _n}"
        _x = _cx + (JUMPER_X_OFFSET if _kind == "J" else 0)
        _y = _y0 + _dy - (2.54 if _kind == "J" else 0)  # header origin is pin 1, 2.54 above its centre
        PLACEMENT[_ref] = (round(_x, 3), round(_y, 3), 0)

# Remaining small parts are packed per schematic sheet into these regions (x0, y0, x1, y1).
PACK_REGIONS = {
    "FT2232H USB interface": [(9.5, 0.8, 37.5, 14.5), (31.5, 15.0, 37.5, 48.0), (15.0, 40.0, 31.0, 48.0)],
    "Power and USB-C": [(14.0, 50.0, 37.5, 86.0), (9.5, 80.0, 14.0, 86.0)],
}
PACK_GAP = 0.6

# Silkscreen legend (text, x, y, size)
LEGEND = [
    ("JUMPERS: shunt row 1 = 1V8, row 2 = 3V3, row 3 = 5V", 66.5, 41.8, 1.0),
    ("ONE SHUNT ONLY per channel", 66.5, 43.6, 1.0),
    ("USB GPIO 16ch  1V8/3V3/5V", 24.5, 88.0, 1.2),
    ("J2: odd = CH0..CH15, even = GND", 66.5, 86.8, 1.0),
]
