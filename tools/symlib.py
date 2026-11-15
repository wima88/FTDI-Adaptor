"""Load symbols from the stock KiCad libraries and compute pin endpoints."""
import copy
import math
import os

import sexpr
from sexpr import QStr

KICAD = os.environ.get("KICAD_ROOT", r"C:\Users\Wimansha\AppData\Local\Programs\KiCad\10.0")
SYMBOL_DIRS = [
    os.path.join(os.path.dirname(__file__), "..", "lib"),
    os.path.join(KICAD, "share", "kicad", "symbols"),
]

_libs = {}


def _lib(lib):
    if lib not in _libs:
        for d in SYMBOL_DIRS:
            p = os.path.join(d, lib + ".kicad_sym")
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    tree = sexpr.parse(f.read())
                _libs[lib] = {s[1]: s for s in sexpr.find_all(tree, "symbol")}
                break
        else:
            raise FileNotFoundError(lib)
    return _libs[lib]


def _raw(lib, name):
    sym = copy.deepcopy(_lib(lib)[name])
    ext = sexpr.find(sym, "extends")
    if ext is None:
        return sym
    parent = _raw(lib, ext[1])
    parent_name = parent[1]
    props = sexpr.find_all(sym, "property")
    body = [c for c in parent if not (isinstance(c, list) and c[0] == "property")]
    out = body[:2] + [c for c in body[2:] if not (isinstance(c, list) and c[0] == "symbol")]
    out += props
    for sub in sexpr.find_all(parent, "symbol"):
        sub[1] = QStr(sub[1].replace(parent_name, name, 1))
        out.append(sub)
    out[1] = QStr(name)
    return out


def load_symbol(lib, name):
    sym = _raw(lib, name)
    sym[1] = QStr(f"{lib}:{name}")
    return sym


def _pins(symbol):
    for sub in sexpr.find_all(symbol, "symbol"):
        for pin in sexpr.find_all(sub, "pin"):
            yield pin


def pin_names(symbol):
    return {sexpr.find(p, "name")[1]: sexpr.find(p, "number")[1] for p in _pins(symbol)}


def pin_numbers(symbol):
    return [sexpr.find(p, "number")[1] for p in _pins(symbol)]


def pin_positions(symbol, at, rot=0, mirror=None):
    """Pin number -> (x, y, angle) of the pin's connection point in schematic coords."""
    out = {}
    a = math.radians(rot)
    ca, sa = round(math.cos(a)), round(math.sin(a))
    for p in _pins(symbol):
        px, py, pa = (float(v) for v in sexpr.find(p, "at")[1:4])
        if mirror == "y":
            px, pa = -px, (180 - pa) % 360
        elif mirror == "x":
            py, pa = -py, (-pa) % 360
        rx, ry = px * ca - py * sa, px * sa + py * ca
        out[sexpr.find(p, "number")[1]] = (at[0] + rx, at[1] - ry, (pa + rot) % 360)
    return out
