"""Build KiCad 10 schematic sheets from code.

Every pin gets a short wire stub; the stub end carries a power symbol (for
power nets) or a global label, so connectivity is purely by name.
"""
import math
import uuid as _uuid

import sexpr
import symlib
from sexpr import QStr

PROJECT = "usb_gpio_board"
POWER_NETS = {"GND", "+5V", "+3V3", "+1V8", "VBUS"}
STUB = 2.54
_NS = _uuid.UUID("6f1c2a52-7d0e-4a4c-9c55-2b1f0e9a1d10")
ROOT_UUID = str(_uuid.uuid5(_NS, "root"))
DATE = "2026-11-15"
REV = "2"


def uid(*parts):
    return QStr(str(_uuid.uuid5(_NS, "/".join(str(p) for p in parts))))


def _effects(size=1.27, justify=None, hide=False):
    eff = ["effects", ["font", ["size", size, size]]]
    if justify:
        eff.append(["justify", *justify.split()])
    return [["hide", "yes"], eff] if hide else [eff]


def _r(v):
    return round(v, 4)


def _header(uuid, title):
    return ["kicad_sch", ["version", 20250610], ["generator", QStr("usb_gpio_gen")],
            ["generator_version", QStr("10.0")], ["uuid", QStr(uuid)], ["paper", QStr("A3")],
            ["title_block", ["title", QStr(title)], ["date", QStr(DATE)], ["rev", QStr(REV)]]]


class Sheet:
    _counter = {"pwr": 0}

    def __init__(self, name, title, page):
        self.name, self.title, self.page = name, title, page
        self.uuid = uid("sheet", name)
        self.items = []
        self.lib = {}
        self.refs = set()

    @property
    def path(self):
        return f"/{ROOT_UUID}/{self.uuid}"

    # -- primitives -------------------------------------------------------
    def _symbol(self, lib_id, ref, value, footprint, at, rot, fields):
        if lib_id not in self.lib:
            lib, name = lib_id.split(":")
            self.lib[lib_id] = symlib.load_symbol(lib, name)
        sym = self.lib[lib_id]
        node = ["symbol", ["lib_id", QStr(lib_id)], ["at", _r(at[0]), _r(at[1]), rot], ["unit", 1],
                ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"],
                ["uuid", uid(self.name, ref)]]
        props = {p[1]: p for p in sexpr.find_all(sym, "property")}
        datasheet = props["Datasheet"][2] if "Datasheet" in props else ""
        vals = {"Reference": ref, "Value": value, "Footprint": footprint, "Datasheet": datasheet, **fields}
        a = math.radians(rot)
        # Small two-pin parts: put reference/value beside the body instead of on it.
        beside = len(set(symlib.pin_numbers(sym))) == 2 and not ref.startswith("#")
        for key, val in vals.items():
            src = props.get(key)
            px, py = (float(sexpr.find(src, "at")[1]), float(sexpr.find(src, "at")[2])) if src else (0.0, 0.0)
            x = at[0] + px * math.cos(a) - py * math.sin(a)
            y = at[1] - (px * math.sin(a) + py * math.cos(a))
            just = None
            if beside and key in ("Reference", "Value"):
                x, y, just = at[0] + 2.54, at[1] + (-1.27 if key == "Reference" else 1.27), "left"
            hide = key not in ("Reference", "Value") or (ref.startswith("#") and key == "Reference")
            node.append(["property", QStr(key), QStr(val), ["at", _r(x), _r(y), 0],
                         *_effects(justify=just, hide=hide)])
        for num in dict.fromkeys(symlib.pin_numbers(sym)):
            node.append(["pin", QStr(num), ["uuid", uid(self.name, ref, "pin", num)]])
        node.append(["instances", ["project", QStr(PROJECT),
                                   ["path", QStr(self.path), ["reference", QStr(ref)], ["unit", 1]]]])
        self.items.append(node)
        return sym

    def _wire(self, a, b):
        self.items.append(["wire", ["pts", ["xy", _r(a[0]), _r(a[1])], ["xy", _r(b[0]), _r(b[1])]],
                           ["stroke", ["width", 0], ["type", "default"]], ["uuid", uid(self.name, "w", a, b)]])

    def _power(self, net, at, out_dir):
        Sheet._counter["pwr"] += 1
        ref = f"#PWR{Sheet._counter['pwr']:03d}"
        rot = (out_dir - (270 if net == "GND" else 90)) % 360
        self._symbol(f"power:{net}", ref, net, "", at, rot, {})

    def _label(self, net, at, out_dir):
        just = "left" if out_dir in (0, 90) else "right"
        self.items.append(["global_label", QStr(net), ["shape", "bidirectional"],
                           ["at", _r(at[0]), _r(at[1]), out_dir], ["fields_autoplaced", "yes"],
                           *_effects(justify=just), ["uuid", uid(self.name, "gl", net, at)],
                           ["property", QStr("Intersheetrefs"), QStr("${INTERSHEET_REFS}"),
                            ["at", _r(at[0]), _r(at[1]), 0], *_effects(justify=just, hide=True)]])

    def _no_connect(self, at):
        self.items.append(["no_connect", ["at", _r(at[0]), _r(at[1])], ["uuid", uid(self.name, "nc", at)]])

    # -- public API -------------------------------------------------------
    def place(self, lib_id, ref, value, footprint, at, rot=0, nets=None, nc=(), fields=None, stubs=None):
        """Place a symbol; `nets` maps pin number or name -> net, `nc` lists unconnected pins."""
        nets, nc = dict(nets or {}), set(nc)
        if ref in self.refs:
            raise ValueError(f"duplicate {ref}")
        self.refs.add(ref)
        sym = self._symbol(lib_id, ref, value, footprint, at, rot, fields or {})
        info = {}
        for sub in sexpr.find_all(sym, "symbol"):
            for p in sexpr.find_all(sub, "pin"):
                info[sexpr.find(p, "number")[1]] = (sexpr.find(p, "name")[1], p[1])
        by_pos = {}
        for num, (x, y, ang) in symlib.pin_positions(sym, at, rot).items():
            pname, ptype = info[num]
            if num in nc or pname in nc:
                net = None
            elif num in nets:
                net = nets[num]
            elif pname in nets:
                net = nets[pname]
            elif ptype == "no_connect":
                continue
            else:
                raise ValueError(f"{ref} pin {num} ({pname}) not assigned")
            key = (round(x, 3), round(y, 3))
            if key in by_pos and by_pos[key][0] != net:
                raise ValueError(f"{ref} stacked pins at {key} on different nets")
            by_pos[key] = (net, (ang + 180) % 360, (stubs or {}).get(num, STUB))
        for (x, y), (net, out_dir, length) in by_pos.items():
            if net is None:
                self._no_connect((x, y))
                continue
            dx, dy = round(math.cos(math.radians(out_dir))), -round(math.sin(math.radians(out_dir)))
            end = (x + dx * length, y + dy * length)
            self._wire((x, y), end)
            if net in POWER_NETS:
                self._power(net, end, out_dir)
            else:
                self._label(net, end, out_dir)

    def flag(self, net, at):
        """PWR_FLAG on `net`."""
        Sheet._counter["pwr"] += 1
        ref = f"#FLG{Sheet._counter['pwr']:03d}"
        self.place("power:PWR_FLAG", ref, "PWR_FLAG", "", at, 0, {"1": net})

    def note(self, text, at, size=1.5):
        self.items.append(["text", QStr(text), ["exclude_from_sim", "no"], ["at", _r(at[0]), _r(at[1]), 0],
                           ["effects", ["font", ["size", size, size]], ["justify", "left", "top"]],
                           ["uuid", uid(self.name, "note", at)]])

    def write(self, path):
        tree = _header(self.uuid, self.title) + [["lib_symbols", *self.lib.values()], *self.items]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(sexpr.dump(tree) + "\n")


def write_root(path, title, sheets, notes=()):
    items = []
    for i, s in enumerate(sheets):
        x, y = 30 + (i % 4) * 90, 40 + (i // 4) * 50
        items.append(["sheet", ["at", x, y], ["size", 70, 30], ["exclude_from_sim", "no"], ["in_bom", "yes"],
                      ["on_board", "yes"], ["dnp", "no"], ["fields_autoplaced", "yes"],
                      ["stroke", ["width", 0.1524], ["type", "solid"]], ["fill", ["color", 0, 0, 0, 0.0]],
                      ["uuid", s.uuid],
                      ["property", QStr("Sheetname"), QStr(s.title), ["at", x, _r(y - 0.7), 0],
                       *_effects(justify="left bottom")],
                      ["property", QStr("Sheetfile"), QStr(s.name + ".kicad_sch"), ["at", x, _r(y + 30.6), 0],
                       *_effects(justify="left top", hide=True)],
                      ["instances", ["project", QStr(PROJECT),
                                     ["path", QStr(f"/{ROOT_UUID}"), ["page", QStr(str(s.page))]]]]])
    for text, at in notes:
        items.append(["text", QStr(text), ["exclude_from_sim", "no"], ["at", at[0], at[1], 0],
                      ["effects", ["font", ["size", 1.5, 1.5]], ["justify", "left", "top"]],
                      ["uuid", uid("root", "note", at)]])
    tree = _header(ROOT_UUID, title) + [["lib_symbols"], *items,
                                        ["sheet_instances", ["path", QStr("/"), ["page", QStr("1")]]]]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(sexpr.dump(tree) + "\n")
