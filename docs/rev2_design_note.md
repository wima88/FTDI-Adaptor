# USB Debug/IO Board Rev 2: Design Note

Date: 2026-11-15
Status: schematic generated (`tools/gen_schematic.py`), ERC clean, 40 schematic tests pass. No PCB yet.

## What it is

One USB-C connection to a Linux box that gives SWD, a UART and 5 outputs + 5 inputs, all at one
common target voltage (VIO). It replaces rev 1's 16 output-only channels.

Proven first on the hacked rev 1 board against an FRDM-MCXN947 (2026-11-14): SWD flashing through
the boot-ROM flash API (laptop tools, to be ported into `software/`), UART loopback to 3 Mbaud, and
the 5/5 IO map in both profiles.

## Profiles

The FT2232H has two channels. SWD and the IO share channel A, so the board has two profiles,
selected only by which program opens channel A (same hardware, no jumpers):

| Profile | Channel A owned by | SWD | UART (channel B) | IO |
|---|---|---|---|---|
| 1: debug | OpenOCD | yes | yes | yes, via OpenOCD Tcl port (`ftdi set_signal/get_signal`) |
| 2: test rig | pyftdi (MPSSE GPIO) | idle | yes | yes, direct |

The FT4232H would remove the profiles but costs about twice as much; rejected.

## Pin map (FT2232HL)

| FTDI | Pin | Signal | Notes |
|---|---|---|---|
| ADBUS0 | 16 | SWCLK | gated by TGT_OE |
| ADBUS1 | 17 | SWDIO out | through 1k (R304) onto the SWDIO node |
| ADBUS2 | 18 | SWDIO in | reads the node through 1k (R307) |
| ADBUS3 | 19 | IN4 | input only (JTAG TMS, unused in SWD), through 1k (R124) |
| ADBUS4 | 21 | OUT4 | DTR# in UART mode idles high: harmless, gated by TGT_OE |
| ADBUS5 | 22 | SWDIO_OE | high = board drives SWDIO |
| ADBUS6 | 23 | TGT_OE | master enable, R1 2.2k pull-down |
| ADBUS7 | 24 | nRESET drive | high = Q1 pulls target reset low; RI# = input in UART mode |
| ACBUS0-3 | 26-29 | OUT0-3 | |
| ACBUS4-7 | 30, 32-34 | IN0-3 | through 1k (R120-R123) |
| BDBUS0 | 38 | UART TX | |
| BDBUS1 | 39 | UART RX | |

## Circuit decisions

- **Translators:** SN74LVC1T45 on every target line (14), A side +3V3, B side VIO. Works 1.65-5.5 V
  both sides and goes Hi-Z (Ioff) when VIO is absent.
- **Power-up safety:** FTDI pins are inputs with ~75k pull-ups until configured, so everything that
  could drive the target is gated by TGT_OE (74LVC1G08, R1 2.2k pull-down): outputs and SWCLK stay
  low, SWDIO stays an input. Host order: set levels and SWDIO_OE, then raise TGT_OE.
- **Channel A in UART mode** (blank EEPROM, before OpenOCD/pyftdi open it, after pyftdi closes it):
  ADBUS0 TXD, ADBUS2 RTS#, ADBUS4 DTR# are push-pull outputs idling HIGH. Pin map chosen so this is
  harmless (schematic review 2026-11-15): nRESET is on ADBUS7 (RI#, input) so DTR# can't hold the
  target in reset; ADBUS0 and ADBUS4 only reach gates blocked by TGT_OE; ADBUS2 reads SWDIO through
  1k (R307) so RTS# can't fight U311. IN0-4 also have 1k (R120-R124) between shifter and FTDI.
- **SWDIO:** FTDI resistor trick on the 3.3 V side plus one 1T45 whose DIR = SWDIO_OE AND TGT_OE.
  100k pull-up to VIO (R308) so the line idles high and U311's B input never floats.
- **nRESET:** open drain through a 2N7002 (Q1) with a 10k gate pull-down; never drives high.
- **UART TX is not gated** so a plain serial terminal works without TGT_OE; it idles high.
  RX has a 100k pull-up to VIO.
- **Inputs:** 220R series, 100k pull-down (unconnected reads 0), LED shows the level the FTDI reads.
- **Outputs:** 220R series, 100k pull-down, LED shows the commanded state.
- **VIO:** one 2x4 checkerboard jumper, rows 1V8 / 3V3 / 5V / TGT (VTref from J2 pin 1). A shunt in
  any orientation selects exactly one source. 10k bleed, VIO LED (D2), TGT_OE LED (D3).
  D2 is driven at 3.3 V by a spare 1T45 (U500, A side on VIO) so it lights at any VIO 1.65-5.5 V;
  a green LED straight on VIO would stay dark at 1.8 V.
- **Connectors:** J2 = J-Link 20-pin keyed IDC header (1 VTref, 5 UART_TX, 7 SWDIO, 9 SWCLK,
  15 nRESET, 17 UART_RX, even = GND) so the universal J-Link/Tag-Connect adapter plugs straight in.
  J3 = IO 2x10 (odd 1-9 OUT0-4, 11-19 IN0-4, even GND).
  J6 (1.27 mm, through-hole) and J7 (2.54 mm, keyed box header) = Cortex 10-pin with the same pinout as the
  adapter's 10-pin outputs: 1 VTref, 2 SWDIO, 4 SWCLK, 7 UART_RX, 8 UART_TX, 10 nRESET, 3/5/9 GND,
  6 SWO n/c. J2/J6/J7 are wired in parallel: connect one target at a time.
- **Unchanged from rev 1:** USB-C, CC resistors, USBLC6, polyfuse, ferrites, AMS1117 3.3/1.8 V with
  tantalum output caps, FTDI support circuit, 93LC56B EEPROM, 0603/0805 hand-solder footprints.

## OpenOCD (profile 1)

```
ftdi layout_init 0x0000 0x0ff3
ftdi layout_signal SWD_EN -data 0
ftdi layout_signal SWDIO_OE -data 0x0020
ftdi layout_signal nSRST -ndata 0x0080
ftdi layout_signal TGT_OE -data 0x0040
reset_config srst_only srst_push_pull
```

## Parts (from `passive-inventory-2026-11-15.csv`)

Reused from the rev 1 stock (Location 02): all resistors and caps (100nF: 52 of ~400 on hand),
LEDs, 1T45 (15 of 20), 1G08 (7 of 20), regulators, USB parts, crystal, shunts. The FT2232HL and
93LC56B are taken off the rev 1 board. None of the Location 01 parts fit (60 V P-FET, 5 A fuse,
12 V zener, SMCJ26 TVS, 4-pin connector, 5 mm LEDs).

To buy:
- 2N7002 (SOT-23) x1.
- 2x10 keyed IDC box header (J-Link) x1.
- 2x10 and 2x4 2.54 mm pin headers (or snap from a strip).
- 2x5 1.27 mm through-hole pin header (J6), e.g. Samtec FTSH-105-01-F-DV-K (shrouded) or a plain 2x5 1.27 mm header.
- 2x5 2.54 mm keyed IDC box header (J7).

## Open items

1. PCB: placed, 100 x 94 mm; USB pair routed (copied from rev 1); the rest to be hand-routed.
2. Port the rev 1 hack tools (laptop `~/mcxn-swd`: flash.sh, mcxn_flash.tcl, boardio.py) into
   `software/` with the rev 2 OpenOCD config.
3. Optional: 4-line ESD arrays (DT1140-04LP, 5 in stock) on the target lines; left out for now.
