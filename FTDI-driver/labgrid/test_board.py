"""Board-only tests: need nothing but the FTDI-Adaptor on USB (no jumpers, no target)."""

import subprocess

import pytest


def test_channel_a_is_open(io):
    """The IO driver owns channel A and comes up in the safe state."""
    assert io.get_target_enable(), "TGT_OE should be high after activate (LED D3 on)"
    assert not io.get_reset(), "nRESET driver should be released"
    assert not any(io.read_outputs().values()), "all outputs should start low"


@pytest.mark.parametrize("output_name", ["OUT0", "OUT1", "OUT2", "OUT3", "OUT4"])
def test_output_drives_ftdi_pin(outputs, output_name):
    """Each output follows set() on the FTDI pin (checked by reading the pin back)."""
    output = outputs[output_name]
    output.set(True)
    assert output.get() is True
    output.set(False)
    assert output.get() is False


def test_outputs_are_independent(io):
    """Setting one output leaves the others alone."""
    io.set_output("OUT2", True)
    levels = io.read_outputs()
    assert levels == {"OUT0": False, "OUT1": False, "OUT2": True, "OUT3": False, "OUT4": False}


def test_inputs_readable(inputs):
    """Every input returns a bool. Levels are not checked: an unwired fitted input reads 0,
    an unfitted one reads 1 (FTDI internal pull-up)."""
    for input_driver in inputs.values():
        assert isinstance(input_driver.get(), bool)


def test_target_enable_toggles(io):
    io.set_target_enable(False)
    assert not io.get_target_enable()
    io.set_target_enable(True)
    assert io.get_target_enable()


def test_reset_driver(target, io):
    io.set_reset(True)
    assert io.get_reset(), "nRESET driver pin should be high while reset is asserted"
    io.set_reset(False)
    reset = target.get_driver("ResetProtocol")
    reset.reset()
    assert not io.get_reset(), "reset() should release nRESET afterwards"


def test_console_opens(console):
    """Channel B (UART) opens and accepts writes, independent of channel A."""
    console.write(b"\r\n")


def test_openocd_hands_channel_a_back(io, openocd):
    """OpenOCD can open channel A while the IO driver is active, and the IO comes back with the
    outputs where they were. Without a target OpenOCD fails at 'cannot read IDR' (fine here);
    'unable to open ftdi device' would mean the hand-off failed."""
    io.set_output("OUT1", True)
    try:
        log = openocd.execute(["init", "shutdown"])
    except subprocess.CalledProcessError as error:
        log = error.output
    assert "unable to open ftdi device" not in log.lower(), log
    assert "ftdi" in log.lower() or "swd" in log.lower(), log
    assert io.get_output("OUT1"), "OUT1 should be restored after OpenOCD released channel A"
    assert io.get_target_enable()
