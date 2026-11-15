"""Shared helpers: run kicad-cli, generate the schematic, parse the netlist."""
import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import sexpr  # noqa: E402

KICAD = os.environ.get("KICAD_ROOT", r"C:\Users\Wimansha\AppData\Local\Programs\KiCad\10.0")
CLI = os.path.join(KICAD, "bin", "kicad-cli.exe")
BUILD = os.path.join(ROOT, "build")
SCHDIR = os.path.join(BUILD, "schtest")  # tests never write into the project folder
SCH = os.path.join(SCHDIR, "usb_gpio_board.kicad_sch")


def cli(*args):
    return subprocess.run([CLI, *args], cwd=ROOT, capture_output=True, text=True)


_cache = {}


def design():
    """Generate the schematic once per test run; return (nets, values)."""
    if "design" not in _cache:
        import gen_schematic
        os.makedirs(SCHDIR, exist_ok=True)
        shutil.copy(os.path.join(ROOT, "usb_gpio_board.kicad_pro"), SCHDIR)
        gen_schematic.main(SCHDIR)
        net = os.path.join(BUILD, "usb_gpio_board.net")
        r = cli("sch", "export", "netlist", "--format", "kicadsexpr", "-o", net, SCH)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)
        with open(net, encoding="utf-8") as f:
            tree = sexpr.parse(f.read())
        values, fps = {}, {}
        for comp in sexpr.find_all(sexpr.find(tree, "components"), "comp"):
            values[sexpr.find(comp, "ref")[1]] = sexpr.find(comp, "value")[1]
            fps[sexpr.find(comp, "ref")[1]] = sexpr.find(comp, "footprint")[1]
        _cache["footprints"] = fps
        nets = {}
        for net_node in sexpr.find_all(sexpr.find(tree, "nets"), "net"):
            name = sexpr.find(net_node, "name")[1].rsplit("/", 1)[-1]
            nodes = {(sexpr.find(n, "ref")[1], sexpr.find(n, "pin")[1])
                     for n in sexpr.find_all(net_node, "node")}
            nets.setdefault(name, set()).update(nodes)
        _cache["design"] = (nets, values)
    return _cache["design"]


def footprints():
    """ref -> footprint lib id, from the same netlist as design()."""
    design()
    return _cache["footprints"]


def net_of(ref, pin):
    nets, _ = design()
    for name, nodes in nets.items():
        if (ref, pin) in nodes:
            return name
    return None


def refs_on(net):
    nets, _ = design()
    return {r for r, _ in nets.get(net, set())}
