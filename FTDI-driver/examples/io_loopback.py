#!/usr/bin/env python3
"""Example 4 - IO loopback: drive each output and check that only its jumpered input follows.

    ./io_loopback.py                              # OUT0->IN0, OUT1->IN1, 10 cycles, profile 2
    ./io_loopback.py OUT0=IN1 OUT1=IN0            # your jumper pairs
    ./io_loopback.py OUT0=IN0 --cycles 100 -p 1   # through a running ../session.sh

J3 pins: OUT0-4 = 1, 3, 5, 7, 9   IN0-4 = 11, 13, 15, 17, 19   (even pins GND)
e.g. OUT0->IN0 = jumper J3 pin 1 to pin 11.
VIO must be on (J5 shunt, D2 lit). Exits 0 on PASS, 1 on FAIL.
"""
import argparse
import os
import sys

# boardio.py (in ../tools) holds the pin map and the two ways of talking to the board.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
from boardio import INS, OUTS, Profile1, Profile2, fmt, inputs  # noqa: E402


def parse_pairs(parser, pair_texts):
    """Turn 'OUT0=IN1' strings from the command line into {'OUT0': 'IN1'}."""
    pairs = {}
    for pair_text in pair_texts:
        output_name, input_name = pair_text.upper().split("=")
        if output_name not in OUTS or input_name not in INS:
            parser.error("bad pair %s (use OUT0-4=IN0-4)" % pair_text)
        pairs[output_name] = input_name
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pairs", nargs="*", default=["OUT0=IN0", "OUT1=IN1"], help="OUTn=INm jumper pairs")
    parser.add_argument("-p", "--profile", type=int, choices=(1, 2), default=2)
    parser.add_argument("--cycles", type=int, default=10)
    args = parser.parse_args()

    pairs = parse_pairs(parser, args.pairs)
    # Only inputs with a jumper on them are checked. Unfitted input stages float high on the
    # FTDI's internal pull-ups, so checking them would give false failures.
    jumpered_inputs = sorted(set(pairs.values()))

    # Profile 1: IO through a running OpenOCD (session.sh). Profile 2: open FTDI channel A directly.
    board = Profile1() if args.profile == 1 else Profile2()
    total_errors = 0
    try:
        # Step 1 - idle check: with every output low, every jumpered input must read 0.
        # A 1 here means a short to VIO, a wrong jumper, or a missing pull-down (R210-R214).
        for output_name in OUTS:
            board.set(output_name, 0)
        idle_state = inputs(board)
        print("all outputs low:", fmt(idle_state))
        for input_name in jumpered_inputs:
            if idle_state[input_name]:
                print("  FAIL %s reads 1 with every output low" % input_name)
                total_errors += 1

        # Step 2 - toggle each output high then low, args.cycles times. After every edge, its own
        # input must match the output level and every other jumpered input must stay 0. This
        # catches open jumpers, dead channels and crossed or shorted lines.
        for output_name, input_name in pairs.items():
            pair_errors = 0
            for _ in range(args.cycles):
                for level in (1, 0):
                    board.set(output_name, level)
                    input_state = inputs(board)
                    expected = {name: (level if name == input_name else 0) for name in jumpered_inputs}
                    actual = {name: input_state[name] for name in jumpered_inputs}
                    if actual != expected:
                        pair_errors += 1
                        if pair_errors <= 3:  # show the first few mismatches, not hundreds
                            print("  %s=%d: expected %s, got %s" % (output_name, level, fmt(expected), fmt(actual)))
            edges = 2 * args.cycles
            print("%s -> %s: %d/%d edges OK  %s"
                  % (output_name, input_name, edges - pair_errors, edges, "PASS" if not pair_errors else "FAIL"))
            total_errors += pair_errors
    finally:
        # Always leave every output low and release the board, even after an error.
        for output_name in OUTS:
            board.set(output_name, 0)
        board.close()

    # Exit code 0 = pass, 1 = fail, so a test script or CI job can check the result.
    print("RESULT:", "PASS" if total_errors == 0 else "FAIL (%d errors)" % total_errors)
    sys.exit(0 if total_errors == 0 else 1)


if __name__ == "__main__":
    main()
