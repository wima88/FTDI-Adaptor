#!/usr/bin/env python3
"""Example 1 - SWD: flash an FRDM-MCXN947 through the rev2 board and check the result.

    ./flash_mcxn.py zephyr.bin                 # program at 0x10000000, verify, reset
    ./flash_mcxn.py zephyr.elf                 # .elf/.hex converted with arm-none-eabi-objcopy
    ./flash_mcxn.py zephyr.bin --addr 0x10010000
    ./flash_mcxn.py --probe                    # connect + read flash geometry only, no writes

Runs OpenOCD with the board config and mcxn947/mcxn_flash.tcl (the boot ROM flash API),
streams its output and exits 0 only if the read-back verify passed.
Needs: J5 shunt on TGT (or 3V3), FRDM powered, SWD cable on J2/J6, no other OpenOCD running.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import time

# Paths are worked out from this file's location, so the script runs from any directory.
EXAMPLES_DIR = os.path.dirname(os.path.abspath(__file__))
DRIVER_DIR = os.path.dirname(EXAMPLES_DIR)  # FTDI-driver/

# OpenOCD prints a licence banner on every start; these lines are hidden from the output.
OPENOCD_BANNER = ("Open On-Chip", "Licensed", "For bug", "\thttp")


def run_openocd(*commands):
    """Run OpenOCD once with the rev2 + MCXN947 configs; return (exit code, full log).

    The three config files are loaded in order:
      rev2-ftdi.cfg   - the board: FT2232H channel A as an SWD adapter, TGT_OE, nRESET via Q1
      target.cfg      - the chip: MCX-N947 Cortex-M33 on SWD access port 0
      mcxn_flash.tcl  - Tcl procs (mcxn_prep, mcxn_flash, ...) that call the chip's boot ROM flash API
    Then "init" connects over SWD, each command runs, and "shutdown" exits.
    """
    openocd_args = ["openocd",
                    "-f", os.path.join(DRIVER_DIR, "interface", "rev2-ftdi.cfg"),
                    "-f", os.path.join(DRIVER_DIR, "mcxn947", "target.cfg"),
                    "-f", os.path.join(DRIVER_DIR, "mcxn947", "mcxn_flash.tcl"),
                    "-c", "init"]
    for command in commands:
        openocd_args += ["-c", command]
    openocd_args += ["-c", "shutdown"]

    # Stream OpenOCD's output live (flashing takes a few seconds) and keep a copy to check afterwards.
    log_lines = []
    process = subprocess.Popen(openocd_args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in process.stdout:
        log_lines.append(line)
        if not line.startswith(OPENOCD_BANNER):
            print("  ocd|", line.rstrip())
    return process.wait(), "".join(log_lines)


def convert_to_binary(image_path):
    """OpenOCD's mcxn_flash takes a raw binary; convert .elf/.hex first.

    objcopy writes the memory image starting at the lowest loaded address, so the .elf
    must be linked to start at the flash address given with --addr (Zephyr's default is).
    """
    if image_path.endswith((".elf", ".hex")):
        binary_path = tempfile.NamedTemporaryFile(suffix=".bin", delete=False).name
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", image_path, binary_path], check=True)
        return binary_path
    return image_path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", nargs="?", help="zephyr.bin / .elf / .hex")
    parser.add_argument("--addr", default="0x10000000", help="flash address (default 0x10000000)")
    parser.add_argument("--probe", action="store_true", help="connect and read flash geometry only")
    args = parser.parse_args()

    start_time = time.monotonic()
    if args.probe:
        # Probe: halt the core, initialise the ROM flash driver (prints the flash geometry),
        # then reset the target so it carries on running its firmware. Nothing is written.
        exit_code, log = run_openocd("mcxn_prep", "mcxn_reset")
        success = exit_code == 0 and "flash: base" in log
        geometry = re.search(r"flash: base (\S+) size (\S+)", log)
        details = "(flash %s, size %s)" % geometry.groups() if geometry else ""
        print("PROBE", "OK" if success else "FAILED", details)
    else:
        if not args.image:
            parser.error("give an image or --probe")
        # Flash: mcxn_flash erases the sectors the image covers, programs it, reads the flash
        # back and compares it with the file ("verify OK"), then resets the target.
        binary_path = convert_to_binary(os.path.realpath(args.image))
        print("flashing %s (%d bytes) at %s" % (args.image, os.path.getsize(binary_path), args.addr))
        exit_code, log = run_openocd("mcxn_flash %s %s" % (binary_path, args.addr))
        # Pass only if OpenOCD exited cleanly AND the read-back verify succeeded.
        success = exit_code == 0 and "verify OK" in log
        print("FLASH", "OK" if success else "FAILED", "in %.1f s" % (time.monotonic() - start_time))

    # The most common failure: the target doesn't answer on SWD at all.
    if not success and "cannot read IDR" in log:
        print("hint: target not answering SWD - check power, J5 shunt, SWD wiring and GND")

    # Exit code 0 = pass, 1 = fail, so a test script or CI job can check the result.
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
