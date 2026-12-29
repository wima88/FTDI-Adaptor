"""Target tests: need a powered target on J2/J6 (MCX-N947 with env-mcxn947.yaml, PY32F002A with
env-py32.yaml).

  pytest --lg-env env-mcxn947.yaml test_flash.py --target                      # probe only
  pytest --lg-env env-mcxn947.yaml test_flash.py --image ~/zephyr.elf          # probe + flash
"""

import pytest


@pytest.mark.needs_target
def test_probe(openocd, io):
    """Connect over SWD and read the flash geometry (no writes), IO comes back afterwards."""
    log = openocd.probe()
    assert "flash" in log.lower(), log
    assert io.get_target_enable()


@pytest.mark.needs_target
@pytest.mark.needs_image
def test_flash_image(strategy, io, pytestconfig):
    """Program, read-back verify (done by the Tcl loader), reset; outputs survive the flash."""
    io.set_output("OUT0", True)
    log = strategy.flash(pytestconfig.getoption("--image"))
    assert "verify OK" in log, log
    assert io.get_output("OUT0"), "OUT0 should be restored after flashing"
