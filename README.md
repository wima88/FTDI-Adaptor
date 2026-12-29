# USB Debug/IO Board rev2 (FT2232H)

One USB-C cable to a Linux PC gives you:

- **SWD**, with nRESET.
- A **UART**.
- **5 outputs + 5 inputs**.

All of them run at one selectable target voltage (VIO = 1.8 V / 3.3 V / 5 V / the target's own
VTref). This folder holds the hardware (KiCad) and the host software (OpenOCD driver) together.

![rev2 top](docs/usb_gpio_board_rev2_top.png)

## Purpose: automated hardware-in-the-loop (HIL) testing

The board lets a Linux PC (a developer machine or a CI runner) run firmware tests on real hardware
with no one at the bench. One script can:

1. **Flash** the build under test over SWD (`flash.sh`, with read-back verify).
2. **Reset** the target (nRESET) and **capture its boot log and test output** on the UART.
3. **Stimulate** the target through the 5 outputs (buttons, sensors, enable lines, ...).
4. **Check** the target's reaction on the 5 inputs (GPIOs, LEDs, status lines, ...) and on the UART.
5. **Debug** a failing run with gdb over the same SWD connection, without re-plugging anything.

SWD, UART and IO all work at the same time over one USB cable, so a test can flash, watch the log
and toggle pins in one session (`FTDI-driver/session.sh`). For pytest-based test suites, the
[labgrid drivers](FTDI-driver/labgrid/README.md) wrap all of this: flash, IO, reset and UART from one
env file. Every line is gated by TGT_OE, so
plugging the board in or rebooting the PC never glitches the target.

A minimal test loop:

```sh
cd FTDI-driver
PY32F002A/flash.sh build/app.elf || exit 1                     # flash + verify
./session.sh py32 >/tmp/ocd.log 2>&1 & OCD=$!; sleep 1          # SWD + IO session
UART=/dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0
stty -F $UART 115200 raw -echo
timeout 5 cat $UART >/tmp/uart.log &                            # capture the log
echo 'reset run' | nc -q1 localhost 4444                        # reset, then start
tools/boardio.py set OUT0=1; sleep 0.2                          # stimulus
tools/boardio.py status | grep -q 'IN0=1' && grep -q 'READY' /tmp/uart.log && echo PASS || echo FAIL
kill $OCD
```

## Capabilities

| Function | What it does | Verified on this board |
|---|---|---|
| SWD | Flash, debug (gdb :3333), read/write memory via stock OpenOCD 0.12 | MCXN947 200 kHz-30 MHz; PY32F002A at 1 MHz |
| Flash loaders | MCXN947 (boot ROM API) and PY32F002A (Puya FLM), erase + program + verify + reset | PY32 full 20 KB in 4.6 s; 7.2 KB app in 1.7 s |
| nRESET | Open-drain pull-low (Q1); OpenOCD `reset` / `srst` | yes |
| UART | FT2232H channel B, standard `/dev/ttyUSB*`, works without OpenOCD | loopback 9600 baud-3 Mbaud, 0 errors |
| Outputs | OUT0-4, push-pull at VIO through 220R | yes: J3 loopback OUT0/OUT1 -> IN0/IN1 at 3.3 V |
| Inputs | IN0-4, logic level at VIO | yes: same loopback, both levels |
| Labgrid | pytest HIL tests: flash, IO, reset, UART through labgrid drivers (`FTDI-driver/labgrid/`) | yes: board tests on MCXN947 and PY32 env files |
| Voltage | One VIO for all lines: 1.8 / 3.3 / 5 V from the board, or the target's VTref (1.65-5.5 V) | 3.3 V and TGT (5 V) |
| Concurrency | SWD + UART + IO at the same time (profile 1); IO + UART without a target (profile 2) | yes |
| Safety | All target drivers gated by TGT_OE; shifters Hi-Z without VIO; nRESET can only pull low | yes (D3 off until enabled) |
| USB | High speed (480 Mbit/s), one cable, no external power | yes |

## Limitations

- **Does not power the target.** The target needs its own supply; the board has no power switch,
  so it can't power-cycle the target, and it doesn't measure current. For power-cycle tests, add a
  USB-switchable supply or relay.
- **Slow, software-timed IO.** Each `set` or `status` is a host round trip, milliseconds in profile 1
  (through OpenOCD's Tcl port). The IO is for static levels and slow stimulus. It can't generate PWM,
  capture edges or time signals, and the inputs are polled, so pulses shorter than the polling interval
  are missed.
- **Few, digital-only lines:** 5 outputs, 5 inputs, no analog. All of them share one VIO, so a target
  with mixed voltage domains can't be driven correctly.
- **Weak outputs.** They are logic-level through 220R. They're fine for driving logic, not LEDs,
  relays or loads.
- **Channel A is shared.** SWD and IO are on the same FTDI channel, so only one program can own it:
  OpenOCD (profile 1) or pyftdi (profile 2). In profile 1, OpenOCD 0.12 exits if the target doesn't
  answer SWD, and the IO goes with it.
- **SWD only.** No JTAG, no SWO/trace (J6 pin 6 isn't connected), one UART without flow control.
- **One target at a time.** J2 and J6 are in parallel.
- **No isolation.** Target ground is tied to the PC's USB ground.
- **Targets supported out of the box:** MCXN947 and PY32F002A. Other Cortex-M parts need their own
  OpenOCD `target.cfg`, and a flash loader if OpenOCD 0.12 has no driver for them.
- **Several boards on one PC** need unique FTDI serial numbers (written to the 93LC56 EEPROM with
  `ftdi_eeprom`), selected with OpenOCD `adapter serial` and the `/dev/serial/by-id/` names. This isn't
  set up yet.

## Folder structure

```
rev2/
├── README.md                     this file
├── usb_gpio_board.kicad_pro      KiCad 10 project (open this)
├── usb_gpio_board.kicad_sch      root schematic
├── usb_gpio_board.kicad_pcb      PCB
├── sheets/                       schematic sub-sheets
│   ├── power_usb.kicad_sch       USB-C, LDOs
│   ├── ftdi.kicad_sch            FT2232HL, EEPROM, crystal
│   ├── debug.kicad_sch           SWD + UART level shifting, nRESET (Q1)
│   ├── outputs.kicad_sch         OUT0-4 (AND gate + shifter + 220R)
│   ├── inputs.kicad_sch          IN0-4 (220R + shifter + 1k)
│   ├── vio_connectors.kicad_sch  J5 VIO select, J2/J3/J6
│   └── notes.kicad_sch
├── 3dmodels/                     project-local 3D models (J1 USB-C)
├── docs/                         final schematic PDF, board render
├── enclosure/                    SolidWorks enclosure + STL (not in git yet)
└── FTDI-driver/                  host software (Linux)
    ├── README.md                 usage, examples, notes
    ├── requirements.txt          Python packages for tools, examples and labgrid
    ├── session.sh                SWD + IO + UART in one OpenOCD session
    ├── interface/                OpenOCD adapter config + IO signal definitions
    ├── mcxn947/                  MCX-N947 target config, Tcl flash loader, flash.sh
    ├── PY32F002A/                PY32F002A target config, Tcl flash loader, flash.sh, algo/
    ├── tools/                    boardio.py (IO), flm2tcl.py (Puya FLM -> Tcl)
    ├── examples/                 flash_mcxn, uart_loopback, blinky, io_loopback (exit 0 = PASS)
    └── labgrid/                  labgrid drivers, env files (MCXN947, PY32), pytest HIL tests
```

## Contents

| Path | What |
|---|---|
| [`docs/usb_gpio_board_rev2_schematic.pdf`](docs/usb_gpio_board_rev2_schematic.pdf) | **Final schematic** (all sheets, exported from the KiCad sources here) |
| `usb_gpio_board.kicad_pro/.kicad_sch/.kicad_pcb` | KiCad 10 project: open the `.kicad_pro`. The root schematic and the PCB stay at the top level |
| `sheets/` | Schematic sub-sheets: `power_usb`, `ftdi`, `debug`, `outputs`, `inputs`, `vio_connectors`, `notes` |
| `3dmodels/` | Project-local 3D models (J1 USB-C, HRO TYPE-C-31-M-12) |
| `enclosure/` | SolidWorks enclosure: parts (`.SLDPRT`), assemblies (`.SLDASM`), STL exports for printing (not in git yet) |
| (fabrication) | Not stored: export gerbers, drill and BOM from KiCad (Fabrication outputs) when ordering, so they always match the board |
| [`FTDI-driver/`](FTDI-driver/README.md) | **Host software**: OpenOCD configs, MCXN947 + PY32 flash loaders, IO tool, examples |
| [`FTDI-driver/labgrid/`](FTDI-driver/labgrid/README.md) | **Labgrid drivers + pytest HIL tests** for MCXN947 and PY32 |

## Hardware

- **FT2232HL** (U1), with a 93LC56 EEPROM, 12 MHz crystal, and 3.3 V / 1.8 V LDOs. USB-C runs at
  high speed (480 Mbit/s).
  - **Channel A** (MPSSE) does SWD plus IO.
  - **Channel B** is the UART.
- **Level shifting**: every target line goes through an SN74LVC1T45. The B side runs at VIO and
  goes Hi-Z when VIO is absent.
- **Power-up safety**: everything that could drive the target is gated by **TGT_OE** (ADBUS6, held
  low by R1) through 74LVC1G08s. Nothing reaches the target until the host software enables it.
- **nRESET**: open drain through Q1 (2N7002/BSS138), so it never drives high.
- **The board does not power the target.**

### Jumpers, LEDs

| | |
|---|---|
| **J5 VIO**, one shunt only | row 1 = 1.8 V, row 2 = 3.3 V, row 3 = 5 V, row 4 = **TGT** (VTref from J2/J6 pin 1). No shunt: everything Hi-Z |
| **D2** | VIO present |
| **D3** | TGT_OE high, so outputs and SWD are live (on while OpenOCD runs) |

Use **TGT** whenever the target has its own supply, and always for 5 V targets.

### Connectors

J2 and J6 are wired in parallel: connect one target at a time.

| Connector | Pins |
|---|---|
| **J2** J-Link 20-pin 2.54 mm | 1 VTref, 5 UART_TX (to target RX), 7 SWDIO, 9 SWCLK, 15 nRESET, 17 UART_RX (from target TX), even = GND |
| **J6** Cortex 10-pin 1.27 mm | 1 VTref, 2 SWDIO, 4 SWCLK, 7 UART_RX, 8 UART_TX, 10 nRESET, 3/5/9 GND |
| **J3** IO 2x10 | 1/3/5/7/9 = OUT0-4, 11/13/15/17/19 = IN0-4, even = GND |

#### J2 and the Universal J-Link Adapter

J2 uses the SEGGER J-Link 20-pin **SWD + VCOM** pinout, so it plugs straight into the
[Universal J-Link Adapter](https://github.com/Fescron/universal-jlink-adapter) (Brecht Van
Eeckhoudt, CERN OHL v1.2) with a standard 20-pin ribbon cable. The adapter then gives the
same signals on a 10-pin 2.54 mm header, a 10-pin 1.27 mm header and a TagConnect TC2050 footprint,
plus a reset button. Checked against the adapter's v4.0 schematic and this board's netlist:

| J2 pin | This board | Adapter J1 (J-Link input) | Match |
|---|---|---|---|
| 1 | VTref | VTREF | yes |
| 5 | UART_TX (board -> target) | TXD-TDI (J-Link Tx) | yes |
| 7 | SWDIO | SWDIO-TMS | yes |
| 9 | SWCLK | SWCLK-TCK | yes |
| 15 | nRESET | RESET | yes |
| 17 | UART_RX (target -> board) | RXD (J-Link Rx) | yes |
| 4-20 even | GND | GND | yes |
| 2, 3, 11 | not connected | NC, nTRST, RTCK | unused in SWD |
| 13 | not connected | SWO-TDO | no SWO on this board |
| 19 | not connected | 5V-Supply | this board gives no 5 V |

Adapter jumpers to use with this board: **JP5** closed (VTREF to pin 1), **JP9** closed (reset to
pin 10), **JP6** on RXD and **JP4** closed (UART on the 10-pin pins 7 and 8), **JP3** on GND (pin 5),
**JP7** on GND (pin 9). Leave the **J4** voltage converter unplugged: J2 pin 19 has no 5 V, so the
adapter can't power the target from this board. The adapter's 10-pin output then has the same
pinout as this board's J6 (pin 6, SWO, stays unconnected).

### FTDI channel A map

| Pin | Signal | Pin | Signal |
|---|---|---|---|
| ADBUS0 | SWCLK | ADBUS4 | OUT4 |
| ADBUS1 | SWDIO out (1k R304) | ADBUS5 | SWDIO_OE |
| ADBUS2 | SWDIO in (1k R307) | ADBUS6 | TGT_OE |
| ADBUS3 | IN4 | ADBUS7 | nRESET drive (Q1 gate) |
| ACBUS0-3 | OUT0-3 | ACBUS4-7 | IN0-3 |

Channel B: BDBUS0 = UART TX, BDBUS1 = UART RX.

### Assembly notes (from the first build)

- **R308 must be 100k** (the SWDIO pull-up to VIO). With 220R fitted, SWDIO can't be pulled low
  (it sat at 1.7 V) and SWD fails. Same values: R305, R200-R204 and R210-R214 are 100k;
  R100-R104 are 220R.
- Q1: an N-MOSFET in SOT-23; a BSS138 works in place of the 2N7002.
- Bring-up order that worked:
  1. USB / FTDI (`lsusb` shows `0403:6010`)
  2. VIO (D2)
  3. SWD/debug block (D3 lights under OpenOCD)
  4. UART
  5. outputs
  6. inputs

## Linux setup guide

Tested on Ubuntu 26.04 with the stock packages.

**1. Install the packages:**

```sh
sudo apt install openocd picocom netcat-openbsd python3-venv git
```

**2. Get USB permissions.** The `openocd` package already ships udev rules for FTDI `0403:6010`
(`/usr/lib/udev/rules.d/60-openocd.rules`, group `plugdev`). The UART needs `dialout`.

```sh
sudo usermod -aG plugdev,dialout $USER      # then log out and back in
sudo udevadm control --reload && sudo udevadm trigger
```

**3. Get the software.** Clone the repo, then:

```sh
cd usb_gpio_board/rev2/FTDI-driver
chmod +x session.sh */flash.sh tools/*.py   # if your checkout lost the exec bits
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # pyftdi, pyserial (examples, boardio -p 2), pyocd
```

**4. Plug in the board and check it:**

```sh
lsusb | grep 0403:6010                       # FT2232H
lsusb -t                                     # the board's port shows 480M (high speed)
ls /dev/serial/by-id/                        # ...FTDI_Dual_RS232-HS-if01-port0 = the UART (channel B)
```

The channel A tty (`-if00`) disappears while OpenOCD or pyftdi has the channel open. That's
expected.

**5. Connect a target:**

1. Fit the J5 shunt: **TGT** for a self-powered target, which is the usual case.
2. Wire J2 or J6 (VTref, SWDIO, SWCLK, GND, plus nRESET/UART if you need them).
3. Power the target.

D2 should be lit.

**6. Test it:**

```sh
PY32F002A/flash.sh --backup /tmp/py32.bin    # read-only test against a PY32
mcxn947/flash.sh --probe                     # read-only test against an FRDM-MCXN947
picocom -b 115200 /dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0
```

**7. Flash, debug and run the examples.** See [`FTDI-driver/README.md`](FTDI-driver/README.md#examples) for the example scripts (flash, UART loopback, blinky, IO loopback):

```sh
PY32F002A/flash.sh app.elf
mcxn947/flash.sh zephyr.bin
./session.sh py32        # gdb :3333 + IO + UART at the same time
```

**If something fails:**

| Symptom | Cause |
|---|---|
| `Error connecting DP: cannot read IDR` | Target unpowered, wrong J5 shunt (a 5 V target on 3V3 fails intermittently), SWD wiring, or no common ground (target GND must connect to a GND pin of J2/J6) |
| `LIBUSB_ERROR_ACCESS` | Not in `plugdev`, or you haven't logged out/in since adding the group |
| D3 lights, then goes off | OpenOCD exited (see its error) |
| Unconnected input reads 1 | Normal only if that input stage isn't fitted (FTDI pull-ups). A fitted input reads 0 when unconnected (100k pull-down) |
