# Labgrid support for the FTDI-Adaptor

> Assisted by: **Claude Code** (Anthropic agent, model Claude Opus 5.5). It wrote the drivers, env
> files and tests, and ran them on the rev2 board, December 2026.

[Labgrid](https://labgrid.readthedocs.io) drivers so pytest HIL tests can flash the target, drive
and read the J3 IO, reset the target and use its UART, all through the FTDI-Adaptor.
Local setup: the board is plugged into the PC that runs pytest (no labgrid coordinator/exporter).

| File | What |
|---|---|
| `ftdi_adaptor.py` | The drivers and the strategy (loaded by the env files via `imports:`) |
| `env-mcxn947.yaml` | Board + NXP MCX-N947 (FRDM-MCXN947) |
| `env-py32.yaml` | Board + Puya PY32F002A (J5 on **TGT** for a 5 V PY32) |
| `conftest.py` | pytest fixtures and the options that enable the wiring-dependent tests |
| `test_board.py` | Board only, nothing connected |
| `test_loopback.py` | J3 output -> input jumpers, J2 TX -> RX jumper |
| `test_flash.py` | SWD probe and flash, needs a target |

## How the board maps to labgrid

| Board function | Labgrid class | Notes |
|---|---|---|
| FT2232H (USB 0403:6010) | `USBDebugger` resource (built in) | udev match; channel A is opened by its bus/address |
| UART, channel B | `USBSerialPort` + `SerialDriver` (built in) | 115200 by default (`speed:` in the env file) |
| Channel A owner | `FTDIAdaptorIODriver` | pyftdi MPSSE GPIO: outputs, inputs, TGT_OE, nRESET |
| OUT0-4 | `FTDIAdaptorOutputDriver` x5 (`out0`..`out4`) | `DigitalOutputProtocol`: `set()`, `get()` |
| IN0-4 | `FTDIAdaptorInputDriver` x5 (`in0`..`in4`) | `DigitalInputProtocol`: `get()` |
| Target reset | `FTDIAdaptorResetDriver` | `ResetProtocol`: `reset()` pulses nRESET low (`delay:` 0.1 s) |
| SWD flash/probe | `FTDIAdaptorOpenOCDDriver` | labgrid's `OpenOCDDriver` + channel A hand-off, `.elf/.hex` -> `.bin`, `probe()` |
| States | `FTDIAdaptorStrategy` | `off`, `idle`, `flashed`; `flash(path)` |

**Channel A hand-off.** SWD and IO share FT2232H channel A, and only one program can open it. The IO
driver holds it with pyftdi; every OpenOCD run (`load`, `execute`, `probe`) releases it, runs
OpenOCD, and reopens it with all outputs, TGT_OE and nRESET restored. While OpenOCD runs (a flash
takes a few seconds) the J3 outputs are switched off, because R1 pulls TGT_OE low.

The built-in labgrid `FTDIGPIODriver` doesn't fit this board: it uses bit-bang mode on ADBUS only,
while OUT0-3/IN0-3 are on ACBUS and SWD needs MPSSE.

## Setup (Linux, once)

Do the [Linux setup guide](../../README.md#linux-setup-guide) first (OpenOCD, udev rules,
`plugdev`/`dialout` groups). Then:

```sh
sudo apt install python3-venv gcc-arm-none-eabi    # venv support; objcopy for .elf images
cd ~/FTDI-Adaptor/FTDI-driver
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt         # includes labgrid and pytest
```

## Running the tests

```sh
cd ~/FTDI-Adaptor/FTDI-driver/labgrid
source ../.venv/bin/activate

# board only (nothing connected): 12 tests, the rest are skipped
pytest --lg-env env-mcxn947.yaml -rs

# J3 jumpers 1->11 (OUT0->IN0) and 3->13 (OUT1->IN1), J5 on 3V3
pytest --lg-env env-mcxn947.yaml --io-loopback OUT0=IN0,OUT1=IN1

# J2 jumper 5->17 (TX->RX)
pytest --lg-env env-mcxn947.yaml --uart-loopback

# FRDM-MCXN947 wired and powered: probe only, or probe + flash
pytest --lg-env env-mcxn947.yaml --target
pytest --lg-env env-mcxn947.yaml --image ~/zephyrproject/build/zephyr/zephyr.elf

# PY32F002A (J5 on TGT)
pytest --lg-env env-py32.yaml --image ~/puya32/ws2811-controller/Build/app.elf
```

Options combine, e.g. `--io-loopback OUT0=IN0,OUT1=IN1 --uart-loopback --image app.elf`. Add `-v`
for one line per test, `--lg-log` to save the console log, `-s` to see OpenOCD output live.

Verified on the rev2 board (December 2026), nothing connected: 12 passed, 15 skipped, with both env
files. The OpenOCD hand-off test reaches `cannot read IDR` (no target) and gets the outputs back.

## Writing your own tests

The pytest plugin gives a `target` fixture; `conftest.py` adds `strategy`, `io`, `outputs`,
`inputs`, `console` and `openocd`.

```python
def test_led_follows_button(strategy, outputs, inputs, console):
    strategy.flash("build/zephyr/zephyr.elf")        # SWD flash, IO comes back afterwards
    console.expect("Booting Zephyr", timeout=5)      # UART on channel B
    outputs["OUT0"].set(True)                        # drive the target's button input
    assert inputs["IN0"].get()                       # read the target's LED output
```

Outside pytest:

```python
from labgrid import Environment
target = Environment("env-mcxn947.yaml").get_target()
strategy = target.get_driver("FTDIAdaptorStrategy")
strategy.transition("idle")
strategy.io.set_output("OUT0", True)
print(strategy.io.read_inputs())
target.cleanup()
```

## Limitations

- Local only. Using it through a labgrid exporter would need network versions of the IO driver.
- One board per PC as written: with several FT2232H boards, add `ID_PATH` (USB port) or
  `ID_SERIAL_SHORT` (needs a programmed EEPROM) to both `match:` blocks.
- `FTDIAdaptorOpenOCDDriver` doesn't support labgrid's `interface_config`/`board_config`; list
  the config files under `config:`.
- IO timing is USB round-trip software timing (around 1 ms per call), not for fast protocols.
- A failed `transition()` leaves the strategy broken for the rest of the session (labgrid's
  `never_retry` rule); `strategy.flash()` does not.
