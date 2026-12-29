"""Labgrid drivers and strategy for the FTDI-Adaptor (USB debug/IO board rev2, FT2232H).

Load from a labgrid environment file with:   imports: [ftdi_adaptor.py]

What runs where on the board:
  FT2232H channel A (MPSSE)  SWD + OUT0-4 + IN0-4 + TGT_OE + nRESET driver
  FT2232H channel B (UART)   target UART -> use labgrid's own USBSerialPort + SerialDriver

Channel A can only be opened by one program at a time. FTDIAdaptorIODriver owns it with pyftdi
while tests drive IO; FTDIAdaptorOpenOCDDriver releases it for the length of each OpenOCD run
(flash, probe) and then reopens it with the outputs restored. Tests never have to care.

Drivers (all bind to the USBDebugger resource of the board, directly or through the IO driver):
  FTDIAdaptorIODriver        owns channel A: outputs, inputs, TGT_OE, nRESET
  FTDIAdaptorOutputDriver    one J3 output    (DigitalOutputProtocol), attribute pin: OUT0..OUT4
  FTDIAdaptorInputDriver     one J3 input     (DigitalInputProtocol),  attribute pin: IN0..IN4
  FTDIAdaptorResetDriver     target reset pulse on nRESET (ResetProtocol)
  FTDIAdaptorOpenOCDDriver   labgrid's OpenOCDDriver + channel A hand-off, .elf/.hex -> .bin,
                             probe(), returns the OpenOCD log
  FTDIAdaptorStrategy        states: off -> idle -> flashed

Assisted by: Claude Code (Anthropic agent, model Claude Opus 5.5)
"""

import enum
import os
import subprocess
import tempfile
import time
from itertools import chain

import attr

from labgrid.driver import Driver, OpenOCDDriver
from labgrid.factory import target_factory
from labgrid.protocol import DigitalInputProtocol, DigitalOutputProtocol, ResetProtocol
from labgrid.step import step
from labgrid.strategy import Strategy, StrategyError, never_retry
from labgrid.util.helper import processwrapper
from labgrid.util.managedfile import ManagedFile

FTDI_VENDOR_ID = 0x0403
FT2232H_PRODUCT_ID = 0x6010
CHANNEL_A = 1  # pyftdi interface number of FT2232H channel A

# Channel A bit numbers: ADBUS0-7 = bits 0-7, ACBUS0-7 = bits 8-15 (same map as tools/boardio.py)
OUTPUT_BITS = {"OUT0": 1 << 8, "OUT1": 1 << 9, "OUT2": 1 << 10, "OUT3": 1 << 11, "OUT4": 1 << 4}
INPUT_BITS = {"IN0": 1 << 12, "IN1": 1 << 13, "IN2": 1 << 14, "IN3": 1 << 15, "IN4": 1 << 3}
TARGET_ENABLE_BIT = 1 << 6  # ADBUS6 TGT_OE: high = SWD buffers and J3 outputs enabled (LED D3)
RESET_DRIVE_BIT = 1 << 7    # ADBUS7: high = Q1 pulls target nRESET low
# Every FTDI pin that is an output on rev2: SWCLK, SWDIO out, OUT4, SWDIO_OE, TGT_OE, nRESET drive,
# OUT0-3. SWCLK/SWDIO stay low while the IO driver owns the channel.
PIN_DIRECTION = 0x0FF3

# MPSSE opcodes (FTDI AN_108)
SET_BITS_LOW, GET_BITS_LOW, SET_BITS_HIGH, GET_BITS_HIGH, SEND_IMMEDIATE = 0x80, 0x81, 0x82, 0x83, 0x87


@target_factory.reg_driver
@attr.s(eq=False)
class FTDIAdaptorIODriver(Driver):
    """Owns FT2232H channel A and drives the J3 IO, TGT_OE and the nRESET transistor.

    The requested output levels are remembered across deactivate/activate, so a flash in the
    middle of a test puts every output back where it was afterwards.
    """

    bindings = {"interface": "USBDebugger"}
    frequency = attr.ib(default=1e6, converter=float)  # MPSSE clock; irrelevant for GPIO use

    def __attrs_post_init__(self):
        super().__attrs_post_init__()
        self._ftdi = None
        self._requested_outputs = 0  # OUTPUT_BITS that should be high
        self._target_enabled = True
        self._reset_asserted = False

    # --- channel A ownership -----------------------------------------------------------------
    def on_activate(self):
        from pyftdi.ftdi import Ftdi  # imported here so the env file loads without pyftdi

        ftdi = Ftdi()
        # Opening by bus/address picks exactly the board labgrid matched via udev.
        ftdi.open_mpsse(
            FTDI_VENDOR_ID,
            FT2232H_PRODUCT_ID,
            bus=self.interface.busnum,
            address=self.interface.devnum,
            interface=CHANNEL_A,
            direction=PIN_DIRECTION,
            initial=self._pin_levels(),
            frequency=self.frequency,
        )
        self._ftdi = ftdi

    def on_deactivate(self):
        # Releasing the channel turns every pin back into an input: R1 then pulls TGT_OE low,
        # so all J3 outputs and the SWD buffers switch off until the channel is opened again.
        self._ftdi.close(freeze=False)
        self._ftdi = None

    # --- low level ---------------------------------------------------------------------------
    def _pin_levels(self):
        levels = self._requested_outputs
        if self._target_enabled:
            levels |= TARGET_ENABLE_BIT
        if self._reset_asserted:
            levels |= RESET_DRIVE_BIT
        return levels

    def _write_pins(self):
        levels = self._pin_levels()
        self._ftdi.write_data(bytes((
            SET_BITS_LOW, levels & 0xFF, PIN_DIRECTION & 0xFF,
            SET_BITS_HIGH, (levels >> 8) & 0xFF, (PIN_DIRECTION >> 8) & 0xFF,
        )))

    def _read_pins(self):
        """Actual level of all 16 channel A pins (outputs read back what the FTDI drives)."""
        self._ftdi.write_data(bytes((GET_BITS_LOW, GET_BITS_HIGH, SEND_IMMEDIATE)))
        reply = b""
        for _ in range(10):
            reply += self._ftdi.read_data_bytes(2 - len(reply), attempt=4)
            if len(reply) == 2:
                return reply[0] | (reply[1] << 8)
        raise IOError("FT2232H channel A did not answer a GPIO read")

    # --- public API ----------------------------------------------------------------------------
    @Driver.check_active
    @step(args=["pin", "status"])
    def set_output(self, pin, status):
        bit = OUTPUT_BITS[pin]
        if status:
            self._requested_outputs |= bit
        else:
            self._requested_outputs &= ~bit
        self._write_pins()

    @Driver.check_active
    def get_output(self, pin):
        """Level the FTDI drives on the output pin (read back from the pin, not the cache)."""
        return bool(self._read_pins() & OUTPUT_BITS[pin])

    @Driver.check_active
    def get_input(self, pin):
        return bool(self._read_pins() & INPUT_BITS[pin])

    @Driver.check_active
    def read_inputs(self):
        """All inputs at once (one USB round trip): {"IN0": False, ...}."""
        pins = self._read_pins()
        return {name: bool(pins & bit) for name, bit in INPUT_BITS.items()}

    @Driver.check_active
    def read_outputs(self):
        pins = self._read_pins()
        return {name: bool(pins & bit) for name, bit in OUTPUT_BITS.items()}

    @Driver.check_active
    @step()
    def all_outputs_low(self):
        self._requested_outputs = 0
        self._write_pins()

    @Driver.check_active
    @step(args=["enabled"])
    def set_target_enable(self, enabled):
        """TGT_OE. False switches off every J3 output and the SWD buffers (target isolated)."""
        self._target_enabled = bool(enabled)
        self._write_pins()

    @Driver.check_active
    def get_target_enable(self):
        return bool(self._read_pins() & TARGET_ENABLE_BIT)

    @Driver.check_active
    @step(args=["asserted"])
    def set_reset(self, asserted):
        """True holds the target in reset (Q1 pulls nRESET low), False releases it."""
        self._reset_asserted = bool(asserted)
        self._write_pins()

    @Driver.check_active
    def get_reset(self):
        """True while the nRESET driver pin is high (target held in reset)."""
        return bool(self._read_pins() & RESET_DRIVE_BIT)


@target_factory.reg_driver
@attr.s(eq=False)
class FTDIAdaptorOutputDriver(Driver, DigitalOutputProtocol):
    """One J3 output. Give each instance a name and a pin in the env file:
         - FTDIAdaptorOutputDriver: {name: out0, pin: OUT0}
    """

    bindings = {"io": "FTDIAdaptorIODriver"}
    pin = attr.ib(default=None, validator=attr.validators.in_(sorted(OUTPUT_BITS)))
    invert = attr.ib(default=False, validator=attr.validators.instance_of(bool))

    @Driver.check_active
    @step(args=["status"])
    def set(self, status):
        self.io.set_output(self.pin, bool(status) != self.invert)

    @Driver.check_active
    @step(result=True)
    def get(self):
        return self.io.get_output(self.pin) != self.invert


@target_factory.reg_driver
@attr.s(eq=False)
class FTDIAdaptorInputDriver(Driver, DigitalInputProtocol):
    """One J3 input. Env file:  - FTDIAdaptorInputDriver: {name: in0, pin: IN0}"""

    bindings = {"io": "FTDIAdaptorIODriver"}
    pin = attr.ib(default=None, validator=attr.validators.in_(sorted(INPUT_BITS)))
    invert = attr.ib(default=False, validator=attr.validators.instance_of(bool))

    @Driver.check_active
    @step(result=True)
    def get(self):
        return self.io.get_input(self.pin) != self.invert


@target_factory.reg_driver
@attr.s(eq=False)
class FTDIAdaptorResetDriver(Driver, ResetProtocol):
    """Pulses the target nRESET low through Q1 (J2 pin 15 / J6 pin 10)."""

    bindings = {"io": "FTDIAdaptorIODriver"}
    delay = attr.ib(default=0.1, converter=float)  # seconds the target is held in reset

    @Driver.check_active
    @step()
    def reset(self, mode=None):
        self.io.set_reset(True)
        time.sleep(self.delay)
        self.io.set_reset(False)


@target_factory.reg_driver
@attr.s(eq=False)
class FTDIAdaptorOpenOCDDriver(OpenOCDDriver):
    """labgrid's OpenOCDDriver, made safe for the shared channel A.

    Extras over the stock driver:
      * every OpenOCD run first deactivates the IO driver (and its output/input/reset drivers),
        then reactivates them, so IO keeps working before and after a flash;
      * load() converts .elf/.hex to .bin (the rev2 Tcl loaders take raw binaries);
      * probe() runs probe_commands (connect + read flash geometry, no writes);
      * load()/execute()/probe() return the OpenOCD log as text; on failure the
        subprocess.CalledProcessError carries it in .output.
    """

    probe_commands = attr.ib(default=None, validator=attr.validators.optional(attr.validators.instance_of(list)))
    objcopy = attr.ib(default="arm-none-eabi-objcopy", validator=attr.validators.instance_of(str))

    def _io_driver(self):
        for driver in self.target.drivers:
            if isinstance(driver, FTDIAdaptorIODriver):
                return driver
        return None

    def _run_commands(self, commands):
        io_driver = self._io_driver()
        released = []
        if io_driver is not None:
            # deactivate() returns io_driver plus every driver bound to it, dependents last
            released = self.target.deactivate(io_driver)
        try:
            return self._run_openocd(commands)
        finally:
            for driver in reversed(released):
                self.target.activate(driver)

    def _run_openocd(self, commands):
        # Same command line as OpenOCDDriver._run_commands, but the log is returned.
        cmd = [self.tool]
        cmd += chain.from_iterable(("--search", path) for path in self.search)
        cmd += self._get_usb_path_cmd()
        cmd += ["--command", "gdb_port disabled", "--command", "telnet_port disabled",
                "--command", "tcl_port disabled"]
        for config in self.config:
            managed_config = ManagedFile(config, self.interface)
            managed_config.sync_to_resource()
            cmd += ["--file", managed_config.get_remote_path()]
        cmd += chain.from_iterable(("--command", command) for command in commands)
        try:
            output = processwrapper.check_output(self.interface.wrap_command(cmd), print_on_silent_log=True)
        except subprocess.CalledProcessError as error:
            # check_output joins the pty lines with "\r"; each line already ends in "\r\n"
            error.output = error.output.decode(errors="replace").replace("\r\n", "\n").replace("\r", "")
            raise
        return output.decode(errors="replace")

    def _to_binary(self, filename):
        if not filename.endswith((".elf", ".hex")):
            return filename, None
        handle, binary = tempfile.mkstemp(suffix=".bin")
        os.close(handle)
        subprocess.run([self.objcopy, "-O", "binary", filename, binary], check=True)
        return binary, binary

    @Driver.check_active
    @step(args=["filename"])
    def load(self, filename=None):
        if filename is None and self.image is not None:
            filename = self.target.env.config.get_image_path(self.image)
        if filename is None:
            raise ValueError("no image given and no 'image' set in the env file")
        binary, temporary = self._to_binary(os.path.abspath(filename))
        try:
            managed_image = ManagedFile(binary, self.interface)
            managed_image.sync_to_resource()
            commands = self.load_commands or ["init", "bootstrap {filename}", "shutdown"]
            return self._run_commands([c.format(filename=managed_image.get_remote_path()) for c in commands])
        finally:
            if temporary:
                os.remove(temporary)

    @Driver.check_active
    @step(args=["commands"])
    def execute(self, commands):
        return self._run_commands(commands)

    @Driver.check_active
    @step()
    def probe(self):
        if not self.probe_commands:
            raise ValueError("no probe_commands set in the env file")
        return self._run_commands(self.probe_commands)


class Status(enum.Enum):
    unknown = 0
    off = 1      # channel A released: TGT_OE low, nothing driven into the target
    idle = 2     # IO + UART active, all outputs low, reset released
    flashed = 3  # default image (env 'image') programmed, then idle


@target_factory.reg_driver
@attr.s(eq=False)
class FTDIAdaptorStrategy(Strategy):
    """Puts the board into a known state.

        strategy.transition("idle")       # IO and console ready, outputs low
        strategy.flash("zephyr.elf")      # flash any image, IO comes back afterwards
        strategy.transition("flashed")    # flash the env file's image, then idle
    """

    bindings = {
        "io": "FTDIAdaptorIODriver",
        "openocd": "FTDIAdaptorOpenOCDDriver",
        "console": "SerialDriver",
    }

    status = attr.ib(default=Status.unknown)

    @never_retry
    @step(args=["status"])
    def transition(self, status, *, step):  # pylint: disable=redefined-outer-name
        if not isinstance(status, Status):
            status = Status[status]
        if status == Status.unknown:
            raise StrategyError(f"can not transition to {status}")
        if status == self.status:
            step.skip("nothing to do")
            return
        if status == Status.off:
            self.target.deactivate(self.io)
            self.target.deactivate(self.console)
        elif status == Status.idle:
            self.target.activate(self.io)
            self.io.all_outputs_low()
            self.io.set_reset(False)
            self.io.set_target_enable(True)
            self.target.activate(self.console)
        elif status == Status.flashed:
            self.transition(Status.idle)
            self.target.activate(self.openocd)
            self.openocd.load()
        else:
            raise StrategyError(f"no transition found from {self.status} to {status}")
        self.status = status

    @step(args=["filename"])
    def flash(self, filename):
        """Flash any image (.bin/.elf/.hex) without changing the strategy state."""
        self.target.activate(self.openocd)
        return self.openocd.load(filename)
