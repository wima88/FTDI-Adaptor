"""Generate the placed (unrouted) PCB from the exported netlist.

Run with KiCad's bundled Python:
    "%KICAD%\\bin\\python.exe" tools/gen_pcb.py [out_dir] [--force] [--sch SCH_DIR] [--rules-only]
Reads build/usb_gpio_board.net, writes <out_dir>/usb_gpio_board.kicad_pcb (default: the
project folder) and updates the net classes / design rules in its .kicad_pro.
Refuses to overwrite an existing board (hand placement/routing) unless --force is given.
--sch names the folder holding the schematic the netlist came from (default: project).
--rules-only only rewrites the net classes / design rules in the .kicad_pro (safe on a routed board).
"""
import glob
import json
import os
import shutil
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(__file__))

import layout  # noqa: E402
import sexpr  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
KICAD = os.environ.get("KICAD_ROOT", r"C:\Users\Wimansha\AppData\Local\Programs\KiCad\10.0")
FP_DIR = os.path.join(KICAD, "share", "kicad", "footprints")
NETLIST = os.path.join(ROOT, "build", "usb_gpio_board.net")
PCB = os.path.join(ROOT, "usb_gpio_board.kicad_pcb")
PRO = os.path.join(ROOT, "usb_gpio_board.kicad_pro")
ROUTED_MARKERS = ("\t(segment", "\t(via", "\t(arc")

POWER_NETS = ["GND", "+5V", "+3V3", "+1V8", "VBUS", "VBUS_F", "VCORE", "VPHY", "VPLL", "VIO"]
# USB 2.0 HS pair, J1 -> U5 -> 10R -> U1. Routed as on rev 1: 0.2 mm, 0.3 mm gap (fits the 0.5 mm
# FTDI pitch). Not 90 ohm on 2-layer 1.6 mm, but the run is ~15 mm, short against HS edges.
USB_NETS = ["USB_D_P", "USB_D_N", "FT_D_P", "FT_D_N"]
MM = pcbnew.FromMM
# JLCPCB 2-layer standard process (min track 0.127 mm = 5 mil)
RULES_MM = {"m_MinClearance": 0.127, "m_TrackMinWidth": 0.127, "m_ViasMinSize": 0.5, "m_MinThroughDrill": 0.3,
            "m_HoleToHoleMin": 0.5, "m_CopperEdgeClearance": 0.3, "m_ViasMinAnnularWidth": 0.1,
            "m_HoleClearance": 0.25}


def read_netlist():
    with open(NETLIST, encoding="utf-8") as f:
        tree = sexpr.parse(f.read())
    comps = []
    for c in sexpr.find_all(sexpr.find(tree, "components"), "comp"):
        props = {sexpr.find(p, "name")[1]: sexpr.find(p, "value")[1] for p in sexpr.find_all(c, "property")}
        comps.append({
            "ref": sexpr.find(c, "ref")[1],
            "value": sexpr.find(c, "value")[1],
            "footprint": sexpr.find(c, "footprint")[1],
            "path": sexpr.find(sexpr.find(c, "sheetpath"), "tstamps")[1] + sexpr.find(c, "tstamps")[1],
            "sheet": props.get("Sheetname", ""),
            "sheetfile": props.get("Sheetfile", ""),
        })
    pads = {}
    for n in sexpr.find_all(sexpr.find(tree, "nets"), "net"):
        name = sexpr.find(n, "name")[1].lstrip("/")
        for node in sexpr.find_all(n, "node"):
            pads[(sexpr.find(node, "ref")[1], sexpr.find(node, "pin")[1])] = name
    return comps, pads


def courtyard(fp):
    bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
    if bb.GetWidth() == 0:
        bb = fp.GetBoundingBox(False)
    pos = fp.GetPosition()
    return (pcbnew.ToMM(bb.GetLeft() - pos.x), pcbnew.ToMM(bb.GetTop() - pos.y),
            pcbnew.ToMM(bb.GetRight() - pos.x), pcbnew.ToMM(bb.GetBottom() - pos.y))


def pack(fps, regions):
    """Shelf-pack footprints (rotation 0) into the regions, tallest first."""
    items = sorted(fps, key=lambda fp: -(courtyard(fp)[3] - courtyard(fp)[1]))
    regions = list(regions)
    x0, y0, x1, y1 = regions.pop(0)
    x, y, row_h = x0, y0, 0.0
    for fp in items:
        l, t, r, b = courtyard(fp)
        w, h = r - l, b - t
        if x + w > x1:
            x, y, row_h = x0, y + row_h + layout.PACK_GAP, 0.0
        if y + h > y1:
            if not regions:
                raise RuntimeError(f"pack regions full at {fp.GetReference()}")
            x0, y0, x1, y1 = regions.pop(0)
            x, y, row_h = x0, y0, 0.0
        fp.SetPosition(pcbnew.VECTOR2I_MM(x - l, y - t))
        x += w + layout.PACK_GAP
        row_h = max(row_h, h)


def add_text(board, text, x, y, size, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(pcbnew.VECTOR2I_MM(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I_MM(size, size))
    t.SetTextThickness(MM(size * 0.15))
    board.Add(t)


def add_zone(board, net, layer):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net)
    z.SetIsFilled(False)
    z.SetLocalClearance(MM(0.3))
    z.SetMinThickness(MM(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    o = z.Outline()
    o.NewOutline()
    m = 0.5
    for x, y in ((m, m), (layout.BOARD_W - m, m), (layout.BOARD_W - m, layout.BOARD_H - m), (m, layout.BOARD_H - m)):
        o.Append(MM(x), MM(y))
    board.Add(z)


def build():
    comps, pad_nets = read_netlist()
    board = pcbnew.NewBoard(PCB)
    nets = {}
    for name in sorted(set(pad_nets.values())):
        nets[name] = pcbnew.NETINFO_ITEM(board, name)
        board.Add(nets[name])

    to_pack = {}
    for c in comps:
        lib, name = c["footprint"].split(":")
        fp = pcbnew.FootprintLoad(os.path.join(FP_DIR, lib + ".pretty"), name)
        if fp is None:
            raise RuntimeError(f"footprint not found: {c['footprint']}")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(c["ref"])
        fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        fp.SetSheetname(c["sheet"])
        fp.SetSheetfile(c["sheetfile"])
        board.Add(fp)
        for pad in fp.Pads():
            net = pad_nets.get((c["ref"], pad.GetNumber()))
            if net:
                pad.SetNet(nets[net])
        if c["ref"] in layout.PLACEMENT:
            x, y, rot, *side = layout.PLACEMENT[c["ref"]]
            fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
            if side == ["B"]:  # bottom side: flip first, then the saved (bottom-view) orientation
                fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            fp.SetOrientationDegrees(rot)
        else:
            to_pack.setdefault(c["sheet"], []).append(fp)
    for sheet, fps in to_pack.items():
        if sheet not in layout.PACK_REGIONS:
            raise RuntimeError(f"no placement for {[f.GetReference() for f in fps]} (sheet {sheet!r})")
        pack(fps, layout.PACK_REGIONS[sheet])

    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetStart(pcbnew.VECTOR2I_MM(0, 0))
    edge.SetEnd(pcbnew.VECTOR2I_MM(layout.BOARD_W, layout.BOARD_H))
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(MM(0.1))
    board.Add(edge)

    for text, x, y in layout.CELL_LABELS:  # signal name under each cell
        add_text(board, text, x, y, 0.8)
    jx, jy = layout.PLACEMENT["J5"][:2]
    for text, dy in layout.VIO_ROWS:  # VIO jumper row labels
        add_text(board, text, jx - 3.6, jy + dy, 0.8)
    for text, x, y, size in layout.LEGEND:
        add_text(board, text, x, y, size)

    # GND pours are left unfilled: the board is routed by hand, then refilled (B) in KiCad.
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        add_zone(board, nets["GND"], layer)
    ds = board.GetDesignSettings()
    for attr, mm in RULES_MM.items():
        setattr(ds, attr, MM(mm))
    pcbnew.SaveBoard(PCB, board)


def write_rules():
    with open(PRO, encoding="utf-8") as f:
        pro = json.load(f)
    ns = pro.setdefault("net_settings", {})
    base = {"bus_width": 12, "clearance": 0.15, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
            "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3, "wire_width": 6, "priority": 2147483647}
    # Signals: 0.127 / 0.127 mm (5 mil, JLCPCB 2-layer minimum). Power and USB keep 0.15 clearance.
    ns["classes"] = [dict(base, name="Default", track_width=0.127, clearance=0.127),
                     dict(base, name="Power", track_width=0.5, via_diameter=0.8, via_drill=0.4, priority=0),
                     dict(base, name="USB", track_width=0.2, diff_pair_width=0.2, diff_pair_gap=0.3, priority=1)]
    ns["netclass_patterns"] = ([{"netclass": "Power", "pattern": n} for n in POWER_NETS]
                               + [{"netclass": "USB", "pattern": n} for n in USB_NETS])
    ns.setdefault("meta", {"version": 4})
    rules = pro.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
    rules.update({"min_clearance": 0.127, "min_track_width": 0.127, "min_via_diameter": 0.5,
                  "min_through_hole_diameter": 0.3, "min_hole_to_hole": 0.5, "min_copper_edge_clearance": 0.3,
                  "min_via_annular_width": 0.1, "min_hole_clearance": 0.25, "min_silk_clearance": 0.0,
                  "min_resolved_spokes": 1})
    with open(PRO, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pro, f, indent=2)
        f.write("\n")


def is_routed(path):
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        return any(line.startswith(ROUTED_MARKERS) for line in f)


def main(argv):
    global PCB, PRO
    force = "--force" in argv
    rules_only = "--rules-only" in argv
    args = [a for a in argv if a not in ("--force", "--rules-only")]
    sch_dir = ROOT
    if "--sch" in args:
        i = args.index("--sch")
        sch_dir = os.path.abspath(args[i + 1])
        del args[i:i + 2]
    out_dir = os.path.abspath(args[0]) if args else ROOT
    PCB = os.path.join(out_dir, "usb_gpio_board.kicad_pcb")
    PRO = os.path.join(out_dir, "usb_gpio_board.kicad_pro")
    if rules_only:  # net classes only; the board file is not touched
        write_rules()
        print("updated net classes in", PRO)
        return 0
    if os.path.exists(PCB) and not force:
        state = "routed" if is_routed(PCB) else "placed (and may hold hand placement)"
        print(f"{PCB} already exists and is {state}; refusing to overwrite it (use --force).", file=sys.stderr)
        return 1
    if out_dir != ROOT:  # project + schematic alongside, for rules and schematic parity
        os.makedirs(out_dir, exist_ok=True)
        for f in glob.glob(os.path.join(sch_dir, "*.kicad_sch")) + [os.path.join(ROOT, "usb_gpio_board.kicad_pro")]:
            shutil.copy(f, out_dir)
    build()
    write_rules()
    print("wrote", PCB)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
