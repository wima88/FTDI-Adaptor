"""Loopback tests: need jumpers on the board.

  pytest --lg-env env-mcxn947.yaml test_loopback.py --io-loopback OUT0=IN0,OUT1=IN1
  pytest --lg-env env-mcxn947.yaml test_loopback.py --uart-loopback          # J2 5 -> 17
"""

import os
import time

import pytest

SETTLE_SECONDS = 0.005  # level shifters + RC filters settle in well under 1 ms


@pytest.mark.io_loopback
def test_inputs_low_at_idle(io, loopback_pairs):
    """All outputs low -> every jumpered input reads 0."""
    time.sleep(SETTLE_SECONDS)
    input_levels = io.read_inputs()
    for output_name, input_name in loopback_pairs.items():
        assert input_levels[input_name] is False, f"{input_name} (from {output_name}) is high at idle"


@pytest.mark.io_loopback
@pytest.mark.parametrize("cycle", range(10))
def test_output_reaches_input(outputs, inputs, io, loopback_pairs, cycle):
    """Each output toggles only its own jumpered input."""
    for output_name, input_name in loopback_pairs.items():
        for level in (True, False):
            outputs[output_name].set(level)
            time.sleep(SETTLE_SECONDS)
            assert inputs[input_name].get() is level, f"{output_name}={level:d} but {input_name}={not level:d}"
            # no other jumpered input may follow this output (crossed or shorted jumpers)
            input_levels = io.read_inputs()
            for other_output, other_input in loopback_pairs.items():
                if other_output != output_name:
                    assert input_levels[other_input] is False, f"{output_name} also drives {other_input}"


@pytest.mark.uart_loopback
@pytest.mark.parametrize("byte_count", [16, 4096])
def test_uart_loopback(console, byte_count):
    """Random bytes out of J2 pin 5 come back on pin 17 unchanged."""
    serial_port = console.serial
    serial_port.reset_input_buffer()
    sent = os.urandom(byte_count)
    serial_port.write(sent)
    serial_port.flush()
    received = b""
    deadline = time.monotonic() + 2 + byte_count * 10 / serial_port.baudrate
    while len(received) < byte_count and time.monotonic() < deadline:
        received += console.read(size=byte_count - len(received), timeout=0.2)
    assert len(received) == byte_count, f"received {len(received)} of {byte_count} bytes"
    assert received == sent
