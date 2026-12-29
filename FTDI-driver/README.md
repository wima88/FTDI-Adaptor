# FTDI-driver: OpenOCD support for the USB debug/IO board rev2 (FT2232H)

> Assisted by: **Claude Code** (Anthropic agent, model Claude Opus 5.5). It wrote the OpenOCD configs,
> the MCXN947/PY32 Tcl flash loaders, `boardio.py`, `flm2tcl.py`, the `examples/` scripts and the `labgrid/` drivers, and verified them on the hand-built
> rev2 board, December 2026.

Stock OpenOCD 0.12 (Ubuntu package): no patched OpenOCD, and no flash driver needed. Channel A of
the FT2232H does SWD plus IO, and channel B is the UART (`/dev/ttyUSB*`). For first-time setup on a
Linux PC, see [`../README.md`](../README.md#linux-setup-guide).

| Path | What |
|---|---|
| `interface/rev2-ftdi.cfg` | Board adapter config (pin map, TGT_OE, SWDIO_OE, nRESET via Q1) |
| `interface/rev2-io.cfg` | OUT0-4 / IN0-4 / TGT_OE as OpenOCD signals (rev2 map: OUT4 = ADBUS4, not rev1's ADBUS7) |
| `interface/rev2-test-signals.cfg` | Static self-test of the SWD lines (meter checks, see the file) |
| `mcxn947/` | FRDM-MCXN947: `target.cfg`, `mcxn_flash.tcl` (boot ROM flash API), `flash.sh` |
| `PY32F002A/` | Puya PY32F002A: `target.cfg`, `py32_flash.tcl` (runs Puya's FLM algorithm), `flash.sh`, `algo/` |
| `session.sh` | SWD + IO + UART at once: `./session.sh py32\|mcxn947` (gdb :3333, telnet :4444, Tcl :6666) |
| `tools/boardio.py` | IO: `status`, `set OUT0=1`, `watch`, `selftest`; `-p 2` = IO without OpenOCD (needs pyftdi) |
| `tools/flm2tcl.py` | Turn a Puya `.FLM` (from the DFP pack) into `algo/<name>.bin/.tcl` (needs pyOCD) |
| `examples/` | Example test scripts: MCXN flash, UART loopback, 1 Hz blinky, IO loopback (see [Examples](#examples)) |
| `labgrid/` | Labgrid drivers + pytest HIL tests for MCXN947 and PY32 (see [`labgrid/README.md`](labgrid/README.md)) |
| `requirements.txt` | Python packages: `pyftdi` (IO without OpenOCD), `pyserial` (UART example), `pyocd` (flm2tcl only), `labgrid` + `pytest` (labgrid tests) |

## Use

```sh
mcxn947/flash.sh zephyr.bin            # or .elf; default addr 0x10000000; --probe = no-write check
PY32F002A/flash.sh app.elf             # or .bin/.hex; default addr 0x08000000
PY32F002A/flash.sh --backup f.bin      # dump all 20 KB
PY32F002A/flash.sh --erase             # chip erase
openocd -f interface/rev2-ftdi.cfg -f PY32F002A/target.cfg   # debug: gdb :3333, telnet :4444
```

The flash scripts erase, program and read back to verify, then reset the target. Each one prints
`verify OK: N bytes identical` on success.

## SWD + IO + UART together

```sh
./session.sh py32                       # terminal 1 (target must answer SWD, or OpenOCD 0.12 exits)
tools/boardio.py set OUT0=1             # any terminal, while gdb is attached too
picocom -b 115200 /dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0
echo 'py32_flash /full/path/app.bin' | nc -q1 localhost 4444    # flash inside the session
```

Profile 1 (above) needs only the Python standard library. With no target connected, use profile 2,
which opens channel A itself with pyftdi: `.venv/bin/python tools/boardio.py -p 2 status` (IO + UART
only).

## Examples

Four small Python scripts in `examples/` show each function of the board. Each one prints what
it's doing and exits with **0 = PASS, 1 = FAIL**, so it can go straight into a test script or CI job.

| Script | Tests | Connect first |
|---|---|---|
| `flash_mcxn.py` | SWD: flash an FRDM-MCXN947, verify by read-back, reset | FRDM on J2 or J6, powered; J5 on **TGT** |
| `uart_loopback.py` | UART: random data TX -> RX at one or more baud rates | Jumper J2 pin **5 -> 17** (or J6 pin 8 -> 7); J5 on **3V3** |
| `blinky.py` | Output: toggle OUT0 at 1 Hz | Nothing (watch LED D100); J5 on **3V3** to see it on J3 pin 1 |
| `io_loopback.py` | Outputs -> inputs: each output must reach only its own input | Jumpers J3 pin **1 -> 11** (OUT0->IN0) and **3 -> 13** (OUT1->IN1); J5 on **3V3** |

J3 pins: OUT0-4 = 1, 3, 5, 7, 9; IN0-4 = 11, 13, 15, 17, 19; even pins are GND.

### One-time setup (Linux terminal)

Do the [Linux setup guide](../README.md#linux-setup-guide) first (OpenOCD, the `plugdev`/`dialout`
groups, then log out and back in). Then, in this folder:

```sh
cd ~/FTDI-Adaptor/FTDI-driver              # wherever you cloned the repo
python3 -m venv .venv                      # private Python environment for the packages
.venv/bin/pip install -r requirements.txt  # pyftdi, pyserial, pyocd, labgrid, pytest
chmod +x examples/*.py                     # make the scripts runnable (once)
```

### Running them

Activate the environment once per terminal; the prompt then starts with `(.venv)`:

```sh
cd ~/FTDI-Adaptor/FTDI-driver
source .venv/bin/activate
```

Then run any example. Each one has `-h` for its options:

```sh
# 1. SWD: flash the MCXN947 (or just check the connection with --probe)
examples/flash_mcxn.py --probe
examples/flash_mcxn.py ~/zephyrproject/build/zephyr/zephyr.bin
examples/flash_mcxn.py zephyr.elf --addr 0x10000000

# 2. UART loopback at several baud rates
examples/uart_loopback.py
examples/uart_loopback.py --baud 9600 115200 1000000 3000000 --bytes 65536

# 3. Blinky: OUT0 at 1 Hz until Ctrl-C (or a fixed number of blinks)
examples/blinky.py
examples/blinky.py --out OUT1 --hz 2 --count 10

# 4. IO loopback with the default jumpers (OUT0->IN0, OUT1->IN1), or your own pairs
examples/io_loopback.py
examples/io_loopback.py OUT0=IN1 OUT1=IN0 --cycles 100

echo $?                                    # exit code of the last run: 0 = PASS, 1 = FAIL
deactivate                                 # leave the environment when done
```

Without activating, call the environment's Python directly instead:
`.venv/bin/python examples/io_loopback.py`.

Expected output from a passing IO loopback:

```
all outputs low: IN0=0 IN1=0 IN2=1 IN3=1 IN4=1
OUT0 -> IN0: 20/20 edges OK  PASS
OUT1 -> IN1: 20/20 edges OK  PASS
RESULT: PASS
```

Inputs without a fitted input stage read 1 (FTDI pull-ups); the script only checks the inputs
that have a jumper on them.

### Profiles: with or without OpenOCD

`blinky.py` and `io_loopback.py` default to **profile 2**: they open FTDI channel A themselves,
so **OpenOCD must not be running**. To run them alongside SWD, start the OpenOCD session first and
add `-p 1`:

```sh
./session.sh mcxn947 &                     # SWD + IO session (needs a target answering SWD)
examples/io_loopback.py -p 1
kill %1                                    # stop OpenOCD when done
```

`uart_loopback.py` uses channel B, so it works either way. `flash_mcxn.py` starts its own
OpenOCD, so stop any running `session.sh` first.

### If an example fails

| Message | Check |
|---|---|
| `received 0` (UART) | TX -> RX jumper fitted? J5 shunt fitted and D2 lit? |
| `expected IN0=1 ..., got IN0=0` (IO) | Jumper fitted on the right J3 pins? D2 lit? Jumpers crossed? Try `OUT0=IN1 OUT1=IN0` |
| `target not answering SWD` (flash) | Target powered, J5 on TGT, SWD wiring and GND |
| `No backend available` / `ModuleNotFoundError: pyftdi` | Environment not active: `source .venv/bin/activate` |
| `USBError: Access denied` / `Permission denied: /dev/...` | Not in `plugdev`/`dialout`, or not logged out and back in |
| `USBError: Resource busy` | OpenOCD or another script has channel A open: stop it, or use `-p 1` |

## Other PY32 parts

The flash algorithm comes from Puya's DFP pack (`Puya.PY32F0xx_DFP.*.pack`, a zip file). Unzip it,
then:

```sh
.venv/bin/python tools/flm2tcl.py /tmp/dfp/Flash/PY32F003xx_32.FLM PY32F002A/algo
openocd ... -c "set PY32_ALGO PY32F003xx_32" -f PY32F002A/py32_flash.tcl ...
```

`algo/PY32F0xx_20.*` (PY32F002A, 20 KB) is already generated and checked in.

## Notes

- **VIO (J5)**: the shifters drive the target at VIO. A 5 V target (the WS2811 board's PY32) needs the
  **TGT** shunt, with J6/J2 pin 1 (VTREF) wired to the target supply. On 3V3, the 3.3 V highs are below
  a 5 V PY32's VIH and SWD drops out intermittently.
- **`Error connecting DP: cannot read IDR`**: the target isn't answering. Check that it is powered,
  that the J5 shunt is right, the SWCLK/SWDIO wiring, and grounding: the target's GND must connect
  to a GND pin of J2/J6. OpenOCD 0.12 exits on this error, so
  D3 (TGT_OE) goes off again.
- **PY32 flash busy**: while erasing or programming, the PY32 doesn't answer debug accesses. So
  `py32_flash.tcl` waits before polling, and re-examines the core if a poll still lands in a busy
  window.
- **MCX-N947 reset-halt**: after a reset, the boot ROM closes debug for a while, so `reset halt`
  doesn't catch the core. `mcxn_flash.tcl` opens a session through the NXP debug mailbox (AP2) when
  needed.
- **Verified** on the rev2 board, December 2026:
  - MCXN947 SWD at 200 kHz to 30 MHz (50/50 reads at each speed).
  - PY32 backup, flash and verify of 20 KB in 4.6 s at 1 MHz.
  - The ws2811-controller app (7.2 KB) flashes in 1.7 s.
  - UART loopback at 9600 baud to 3 Mbaud with 0 errors.
  - SWD + IO + UART run at the same time.
