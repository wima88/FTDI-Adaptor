#!/usr/bin/env python3
"""Rev2 board: 5 outputs + 5 inputs on FT2232H channel A, in either profile.

  Profile 1 (SWD + UART + IO, default): OpenOCD owns channel A (../session.sh running);
             IO goes through OpenOCD's Tcl port 6666 (`ftdi set_signal/get_signal`).
  Profile 2 (IO + UART, no SWD): no OpenOCD; this script opens channel A itself with pyftdi.

  UART is channel B (/dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0) in both profiles.

  ./boardio.py status
  ./boardio.py set OUT0=1 OUT3=1
  ./boardio.py watch
  ./boardio.py selftest              # with OUTn->INn jumpers on J3: which output reaches which input
  ./boardio.py -p 2 set OUT0=1 --keep
"""
import argparse
import os
import re
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

# bit = channel A pin: ADBUS0-7 = bits 0-7, ACBUS0-7 = bits 8-15 (same as interface/rev2-io.cfg)
OUTS = {"OUT0": 1 << 8, "OUT1": 1 << 9, "OUT2": 1 << 10, "OUT3": 1 << 11, "OUT4": 1 << 4}
INS = {"IN0": 1 << 12, "IN1": 1 << 13, "IN2": 1 << 14, "IN3": 1 << 15, "IN4": 1 << 3}
TGT_OE = 1 << 6
# Every FTDI output on rev2: SWCLK, SWDIO out, OUT4, SWDIO_OE, TGT_OE, nRESET drv, OUT0-3
DIR = 0x0FF3


class Profile1:
    """IO through a running OpenOCD (session.sh) Tcl port."""

    def __init__(self, host="127.0.0.1", port=6666):
        try:
            self.k = socket.create_connection((host, port), timeout=5)
        except OSError:
            sys.exit("profile 1: OpenOCD not running (start ../session.sh py32|mcxn947)")

    def _cmd(self, c):
        self.k.sendall(c.encode() + b"\x1a")
        b = b""
        while not b.endswith(b"\x1a"):
            b += self.k.recv(4096)
        return b[:-1].decode().strip()

    def set(self, name, v):
        r = self._cmd("ftdi set_signal %s %d" % (name, v))
        if r:
            raise RuntimeError(r)

    def get(self, name):
        r = self._cmd("capture {ftdi get_signal %s}" % name)
        m = re.search(r"=\s*(0x[0-9a-fA-F]+|\d+)", r)
        if not m:
            raise RuntimeError(r)
        return int(int(m.group(1), 0) != 0)

    def close(self):
        self.k.close()


class Profile2:
    """IO directly on channel A with pyftdi (OpenOCD must NOT be running)."""

    URL = "ftdi://0x0403:0x6010/1"

    def __init__(self, keep=False):
        from pyftdi.gpio import GpioMpsseController
        self.g = GpioMpsseController()
        # same safe start state as OpenOCD: TGT_OE high, outputs/SWCLK/SWDIO_OE/nRESET drv low
        self.val = TGT_OE
        self.g.configure(self.URL, direction=DIR, frequency=1e6, initial=self.val)
        self.keep = keep

    def set(self, name, v):
        bit = OUTS.get(name) or (TGT_OE if name == "TGT_OE" else None)
        if bit is None:
            raise ValueError(name)
        self.val = (self.val | bit) if v else (self.val & ~bit)
        self.g.write(self.val)

    def get(self, name):
        return int(bool(self.g.read()[0] & INS[name]))

    def close(self):
        # keep=True leaves outputs as set; default releases channel A (pins go back to inputs,
        # R1 pulls TGT_OE low, so every target-facing output turns off)
        self.g.close(freeze=self.keep)


def inputs(b):
    return {n: b.get(n) for n in INS}


def fmt(d):
    return " ".join("%s=%d" % kv for kv in d.items())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--profile", type=int, choices=(1, 2), default=1)
    ap.add_argument("--keep", action="store_true", help="profile 2: leave outputs driven after exit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="read IN0-4")
    s = sub.add_parser("set", help="OUTn=0|1 ... (TGT_OE=0|1 too: 0 also disables SWD)")
    s.add_argument("assign", nargs="+")
    w = sub.add_parser("watch", help="print inputs on change (Ctrl-C to stop)")
    w.add_argument("--period", type=float, default=0.05)
    sub.add_parser("selftest", help="find OUT->IN jumpers")
    a = ap.parse_args()

    b = Profile1() if a.profile == 1 else Profile2(keep=a.keep)
    try:
        if a.cmd == "status":
            print(fmt(inputs(b)))
        elif a.cmd == "set":
            for item in a.assign:
                n, v = item.split("=")
                b.set(n.upper(), int(v))
            print("ok;", fmt(inputs(b)))
            if a.profile == 2 and not a.keep:
                print("(profile 2 without --keep: outputs released when this command exits)")
        elif a.cmd == "watch":
            last = None
            while True:
                cur = inputs(b)
                if cur != last:
                    print(time.strftime("%H:%M:%S"), fmt(cur), flush=True)
                    last = cur
                time.sleep(a.period)
        elif a.cmd == "selftest":
            for n in OUTS:
                b.set(n, 0)
            print("all outputs low:", fmt(inputs(b)))
            for n in OUTS:
                b.set(n, 1)
                hi = inputs(b)
                b.set(n, 0)
                lo = inputs(b)
                print("%-4s -> %s" % (n, ", ".join(i for i in INS if hi[i] and not lo[i]) or "-"))
    except KeyboardInterrupt:
        pass
    finally:
        b.close()


if __name__ == "__main__":
    main()
