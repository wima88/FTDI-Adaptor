#!/usr/bin/env python3
"""USB GPIO board demo.

  gpio_demo.py walk            walking one across CH0..CH15, then all low
  gpio_demo.py set 0x8001      set outputs to a 16-bit mask and exit with them held
  gpio_demo.py off             drop OUT_EN (all outputs low) and exit
"""
import argparse
import time

from usb_gpio import UsbGpioBoard


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("walk", "set", "off"))
    ap.add_argument("mask", nargs="?", default="0", help="16-bit mask for 'set' (bit n = CHn)")
    ap.add_argument("--delay", type=float, default=0.2, help="seconds per step for 'walk'")
    ap.add_argument("--serial", help="FTDI serial number; required when several FT2232H devices are attached")
    args = ap.parse_args()

    board = UsbGpioBoard(serial=args.serial)
    board.open()  # OUT_EN low, all channel A pins low
    if args.command == "walk":
        board.enable()
        for ch in range(16):
            board.write(1 << ch)
            time.sleep(args.delay)
        board.write(0)
        board.close()
    elif args.command == "set":
        board.write(int(args.mask, 0))
        board.enable()
        board.close(keep_outputs=True)  # outputs keep their state after the script exits
    else:
        board.close()


if __name__ == "__main__":
    main()
