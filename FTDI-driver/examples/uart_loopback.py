#!/usr/bin/env python3
"""Example 2 - UART: loop the board's TX back to its RX and check every byte.

    ./uart_loopback.py                       # 115200 baud, 4 KB of random data
    ./uart_loopback.py --baud 9600 115200 1000000 3000000
    ./uart_loopback.py --bytes 65536

Wiring: jumper UART TX to UART RX on the target connector:
    J2 pin 5 (TX) <-> J2 pin 17 (RX)     or     J6 pin 8 (TX) <-> J6 pin 7 (RX)
VIO must be on (J5 shunt on 1V8/3V3/5V, D2 lit): TX/RX go through the level shifters.
The UART is FT2232H channel B, so this works with or without OpenOCD running.
Needs pyserial (python3-serial).
"""
import argparse
import os
import sys
import time

import serial

# The board's UART is FTDI channel B = USB interface 1 ("if01"). This by-id name stays the same
# whatever /dev/ttyUSBn number Linux assigns. Interface 0 ("if00") is channel A (SWD/IO).
UART_PORT = "/dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0"

# Write in chunks and read back as we go, so the FTDI's receive buffer never overflows
# at high baud rates (writing 64 KB first and reading afterwards would lose data).
CHUNK_SIZE = 256


def run_loopback(port_path, baud_rate, byte_count):
    """Send byte_count random bytes and read them back; return (errors, bytes received, seconds)."""
    # Random data exercises every bit pattern, unlike repeated text.
    sent = os.urandom(byte_count)
    received = bytearray()

    # timeout=0.2: read() returns after 0.2 s even if fewer bytes arrived, so a missing
    # jumper shows up as "received 0" instead of hanging.
    with serial.Serial(port_path, baud_rate, timeout=0.2) as uart:
        uart.reset_input_buffer()  # drop anything left over from before
        start_time = time.monotonic()
        for offset in range(0, byte_count, CHUNK_SIZE):
            chunk = sent[offset:offset + CHUNK_SIZE]
            uart.write(chunk)
            received += uart.read(len(chunk))

        # Collect any bytes still in flight. Each byte is 10 bits on the wire
        # (start + 8 data + stop), so allow that time plus 1 s of margin.
        deadline = time.monotonic() + 1 + byte_count * 10 / baud_rate
        while len(received) < byte_count and time.monotonic() < deadline:
            received += uart.read(byte_count - len(received))
        elapsed = time.monotonic() - start_time

    # Count bytes that came back different, plus bytes that never came back.
    mismatched = sum(sent_byte != received_byte for sent_byte, received_byte in zip(sent, received))
    missing = byte_count - len(received)
    return mismatched + abs(missing), len(received), elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", default=UART_PORT)
    parser.add_argument("--baud", type=int, nargs="+", default=[115200])
    parser.add_argument("--bytes", type=int, default=4096)
    args = parser.parse_args()

    # Run the loopback once per requested baud rate and report each one.
    any_failed = False
    for baud_rate in args.baud:
        errors, received_count, elapsed = run_loopback(args.port, baud_rate, args.bytes)
        passed = errors == 0
        any_failed |= not passed
        print("%8d baud: sent %d, received %d, errors %d, %.2f s  %s"
              % (baud_rate, args.bytes, received_count, errors, elapsed, "PASS" if passed else "FAIL"))
        if received_count == 0:
            print("          nothing received: check the TX-RX jumper and that VIO (D2) is on")

    # Exit code 0 = every baud rate passed, 1 = at least one failed.
    sys.exit(1 if any_failed else 0)


if __name__ == "__main__":
    main()
