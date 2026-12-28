#!/usr/bin/env python3
"""Example 3 - blinky: toggle an output at 1 Hz (0.5 s high, 0.5 s low).

    ./blinky.py                    # OUT0, profile 2 (no OpenOCD), until Ctrl-C
    ./blinky.py --out OUT1 --hz 2 --count 10
    ./blinky.py -p 1               # through a running ../session.sh (OpenOCD) instead

The output's LED (D100-D104) blinks, and so does J3's pin; a jumpered input shows it too
(printed each edge). VIO must be on for the J3 pin (J5 shunt, D2 lit). Ctrl-C leaves the output low.
"""
import argparse
import os
import sys
import time

# boardio.py (in ../tools) holds the pin map and the two ways of talking to the board.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
from boardio import OUTS, Profile1, Profile2, fmt, inputs  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-p", "--profile", type=int, choices=(1, 2), default=2)
    parser.add_argument("--out", default="OUT0", choices=list(OUTS))
    parser.add_argument("--hz", type=float, default=1.0)
    parser.add_argument("--count", type=int, default=0, help="number of blinks (0 = forever)")
    args = parser.parse_args()

    # Profile 1: IO through a running OpenOCD (session.sh), so SWD and UART stay usable.
    # Profile 2: this script opens FTDI channel A itself (OpenOCD must not be running).
    # Either way, opening the board starts with every output low and TGT_OE on (D3 lit).
    board = Profile1() if args.profile == 1 else Profile2()

    # One blink = one high half-period + one low half-period.
    half_period = 0.5 / args.hz
    next_edge_time = time.monotonic()
    blinks_done = 0
    try:
        while args.count == 0 or blinks_done < args.count:
            for level in (1, 0):
                board.set(args.out, level)
                # Print the output level and all inputs, so a jumpered input can be seen following.
                print("%s=%d   %s" % (args.out, level, fmt(inputs(board))), flush=True)
                # Each edge is scheduled from the start time rather than "sleep 0.5 s after the
                # last edge", so USB delays don't add up and the period doesn't drift.
                next_edge_time += half_period
                time.sleep(max(0.0, next_edge_time - time.monotonic()))
            blinks_done += 1
    except KeyboardInterrupt:
        pass  # Ctrl-C is the normal way to stop
    finally:
        # Always leave the output low and release the board, even after Ctrl-C or an error.
        board.set(args.out, 0)
        board.close()


if __name__ == "__main__":
    main()
