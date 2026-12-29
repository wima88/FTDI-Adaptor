"""pytest fixtures and options for the FTDI-Adaptor labgrid tests.

Tests that need extra wiring are skipped unless the matching option says it is in place:
  --io-loopback OUT0=IN0,OUT1=IN1   jumpers on J3 (output -> input pairs)
  --uart-loopback                   jumper J2 pin 5 (TX) -> pin 17 (RX)
  --target                          target wired to J2/J6 and powered (VTref present)
  --image PATH                      firmware to flash (.bin/.elf/.hex); implies --target
"""

import pytest


def pytest_addoption(parser):
    group = parser.getgroup("ftdi-adaptor")
    group.addoption("--io-loopback", default="", metavar="OUTn=INn,...",
                    help="J3 jumpers fitted, e.g. OUT0=IN0,OUT1=IN1")
    group.addoption("--uart-loopback", action="store_true", help="J2 pin 5 -> pin 17 jumper fitted")
    group.addoption("--target", action="store_true", help="a powered target is on J2/J6")
    group.addoption("--image", default=None, metavar="PATH", help="firmware to flash in test_flash.py")


def pytest_configure(config):
    config.addinivalue_line("markers", "io_loopback: needs --io-loopback jumpers on J3")
    config.addinivalue_line("markers", "uart_loopback: needs --uart-loopback jumper on J2")
    config.addinivalue_line("markers", "needs_target: needs a powered target (--target)")
    config.addinivalue_line("markers", "needs_image: needs --image")


def pytest_collection_modifyitems(config, items):
    have_target = config.getoption("--target") or config.getoption("--image") is not None
    reasons = {
        "io_loopback": (bool(config.getoption("--io-loopback")), "no --io-loopback jumpers given"),
        "uart_loopback": (config.getoption("--uart-loopback"), "no --uart-loopback jumper"),
        "needs_target": (have_target, "no target connected (use --target)"),
        "needs_image": (config.getoption("--image") is not None, "no --image given"),
    }
    for item in items:
        for marker, (enabled, reason) in reasons.items():
            if marker in item.keywords and not enabled:
                item.add_marker(pytest.mark.skip(reason=reason))


@pytest.fixture(scope="session")
def loopback_pairs(pytestconfig):
    """{"OUT0": "IN0", ...} from --io-loopback."""
    pairs = {}
    for pair in filter(None, pytestconfig.getoption("--io-loopback").split(",")):
        output_name, input_name = (part.strip().upper() for part in pair.split("="))
        pairs[output_name] = input_name
    return pairs


@pytest.fixture(scope="session")
def strategy(target):
    """FTDIAdaptorStrategy, already in state idle (IO + UART active, outputs low)."""
    adaptor_strategy = target.get_driver("FTDIAdaptorStrategy")
    adaptor_strategy.transition("idle")
    return adaptor_strategy


@pytest.fixture
def io(strategy):
    """FTDIAdaptorIODriver, with every output low before and after each test."""
    strategy.io.all_outputs_low()
    strategy.io.set_reset(False)
    strategy.io.set_target_enable(True)
    yield strategy.io
    strategy.io.all_outputs_low()


@pytest.fixture
def outputs(target, io):
    """{"OUT0": <DigitalOutputProtocol driver>, ...}"""
    return {f"OUT{n}": target.get_driver("DigitalOutputProtocol", name=f"out{n}") for n in range(5)}


@pytest.fixture
def inputs(target, io):
    """{"IN0": <DigitalInputProtocol driver>, ...}"""
    return {f"IN{n}": target.get_driver("DigitalInputProtocol", name=f"in{n}") for n in range(5)}


@pytest.fixture
def console(strategy):
    return strategy.console


@pytest.fixture
def openocd(strategy):
    strategy.target.activate(strategy.openocd)
    return strategy.openocd
