# USB GPIO Board — Design

Date: 2026-10-28
Status: draft, awaiting approval

## Intent

A small board that lets a Linux PC drive 16 digital outputs over USB, wired into the
NXP MCX-N947 EVK (and similar targets) for test and bring-up. Each output can be set
to 1.8 V, 3.3 V or 5 V logic independently with a jumper, so one board fits whatever
pin it is plugged into.

## Goals

- 16 push-pull outputs, controlled from Linux over USB through an FTDI chip.
- Per-channel output level chosen by jumper: 1.8 V / 3.3 V / 5 V.
- All three rails generated on the board from USB VBUS (no reference from the target).
- Outputs are a guaranteed logic **low** from power-up until host software enables them.
- One LED per channel, lit when that output is logic 1.
- Output connector: 2×16 pin header, 2.54 mm, one row signals, one row GND.
- Hand-solderable by the user; bare PCB fabricated at JLCPCB.
- Delivered as a KiCad 10 project: schematic + 2-layer PCB, passing ERC and DRC,
  with JLCPCB Gerbers/drill, BOM and a schematic PDF.

## Non-goals

- No inputs / readback of target pins (outputs only).
- No JLCPCB SMT assembly files (CPL/LCSC part numbers optional, not required).
- No enclosure.
- No firmware; host side is a short pyftdi example only.

## Anti-goals (would be a failure even if it "works")

- An output that glitches high at plug-in, enumeration, or when the Linux `ftdi_sio`
  driver binds — the EVK pins must never see an unintended high.
- Parts that can't reasonably be hand-soldered (no QFN/BGA, nothing below 0603;
  LQFP 0.5 mm pitch is acceptable).
- A channel whose voltage can't be told at a glance (jumper rails must be silkscreened).

## Constraints

- KiCad 10.0.5 at `C:\Users\Wimansha\AppData\Local\Programs\KiCad\10.0`, using the
  stock libraries wherever a symbol/footprint exists. Project-local library only for
  anything missing.
- USB 2.0 bus-powered, ≤ 500 mA total.
- JLCPCB standard 2-layer process (6/6 mil, 0.3 mm drill min); aim for ≤ 100 × 100 mm
  for the cheap price tier.
- Project folder: `C:\bitPulse\usb_gpio_board` (outside the firmware repos).

## Decided design

### USB and FTDI

- USB-C receptacle (USB 2.0 only, 16-pin), 5.1 kΩ pull-downs on CC1 and CC2, USBLC6-2SC6
  ESD on D+/D−, VBUS through a 500 mA polyfuse and ferrite bead.
- **FT2232HL (LQFP-64)** — *my call, changed from the FT232H discussed in chat.*
  Reason: a blank or default-configured FTDI starts in UART mode, so TXD, RTS# and DTR#
  idle **high** after enumeration before any user software runs. Meeting the "low at boot"
  requirement needs a hardware enable line in addition to the 16 outputs (17 pins).
  The FT232H offers 16 MPSSE GPIO (ACBUS8/9 only as EEPROM-enabled CBUS GPIO, not a
  clean power-up-safe enable); the FT2232H gives channel A for the 16 outputs
  (ADBUS0–7 + ACBUS0–7, pyftdi MPSSE GPIO) and channel B for the enable, where BDBUS7
  (RI#) is an input in default UART mode.
- 12 MHz crystal, 12 kΩ 1 % on REF, **93LC56B** EEPROM (16-bit organisation, required by
  FTDI; gives a fixed serial number so several boards can be told apart; configured with
  FT_PROG or `ftdi_eeprom`).
- FTDI VCCIO/VPHY/VPLL at 3.3 V; VREGIN fed 3.3 V (not 5 V), VCORE from the internal
  1.8 V regulator, per datasheet.
- Note: MPSSE writes CH0–7 (ADBUS) and CH8–15 (ACBUS) as separate bytes, so a 16-bit
  change has a small skew between the two halves; update rate is USB-latency bound (~kHz).

### Output enable (low at boot)

- `OUT_EN` comes from **BDBUS7** (RI# — an input in default UART mode, so never driven at
  power-up) with a 10 kΩ pull-down → low until the host drives it high.
- Each channel's FTDI pin is ANDed with `OUT_EN` at 3.3 V (74LVC1G08 single gates or
  74LVC08 quads — builder's choice) before the level shifter. While `OUT_EN` is low every
  output is driven low, whatever the FTDI pins are doing.
- Host software order (safe even if a previous run left `OUT_EN` high):
  1. open/reset channel B first → `OUT_EN` drops (RI# input + pull-down);
  2. open channel A, set all 16 pins as outputs = 0;
  3. drive `OUT_EN` high.
  On close: drop `OUT_EN`, release channel B, then release channel A.

### Per channel (×16)

- AND gate output → SN74LVC1T45DBV (SOT-23-6), DIR tied high (A→B), VCCA = 3.3 V,
  VCCB = channel rail selected by jumper.
- 2×3 pin header per channel: one column is 1V8 / 3V3 / 5V0, the other column is all
  tied to the channel's VCCB; one shunt across a row picks the level. Silkscreen the
  rail labels and "ONE SHUNT ONLY" — two shunts on one channel short two rails together
  (documented risk, not prevented in hardware — my call).
- 100 nF decoupling on VCCA and on VCCB.
- 10 kΩ bleed resistor VCCB → GND so a missing jumper gives VCCB = 0 V (defined Ioff/Hi-Z).
- 100 kΩ pull-down on the B output so a missing jumper still gives a weak low; a target
  pin with its own pull-up may still read high in that case (documented).
- **220 Ω** series resistor at the output pin. Decided: outputs must survive an
  indefinite short to GND, all 16 at once, at any level. At 5 V that limits each channel
  to ≈ 21 mA (LVC1T45 recommended ±32 mA). Loads are high-impedance logic inputs, so the
  resistor costs no V_OH at 1.8 V; it does slow edges (fine for kHz-rate GPIO).
- Worst case all-16 shorted at 5 V ≈ 340 mA + board ≈ 110 mA → stays inside 500 mA USB.
- LED (0805, green) + resistor driven from the AND gate output (3.3 V side), so the LED
  shows the gated (commanded) output state with the same brightness at every level.
  With no jumper fitted the LED can be lit while the pin is not driven (documented).

### Power

- 5V0 rail = VBUS after fuse and ferrite.
- 3V3: SOT-223 LDO ≥ 800 mA (e.g. AMS1117-3.3) from 5V0 — FTDI, gates, VCCA, EEPROM,
  LEDs, 3.3 V-selected VCCB. Sized for the short-circuit case (16 × 15 mA + board),
  with copper area for ≈ 0.6 W dissipation.
- 1V8: SOT-223 LDO (e.g. AMS1117-1.8) from 5V0 — only feeds 1.8 V-selected VCCB
  (16 shorted ≈ 130 mA, ≈ 0.4 W). Builder may feed it from 3V3 instead if the 3V3
  thermal budget allows.
- Power LED on 3V3. Bulk + ceramic caps per regulator datasheets.

### Connectors and mechanical

- J_OUT: 2×16 male header 2.54 mm. Odd pins = CH0…CH15, even pins = GND.
  Silkscreen channel numbers.
- 4 × M3 mounting holes.
- Passives 0805 by default (0603 acceptable where space demands).

### Host software (my call)

- `software/gpio_demo.py` using pyftdi (`GpioMpssePort` on channel A, `GpioAsyncController`
  on channel B) showing the enable sequence and setting/clearing pins.
- A udev rule snippet so a normal user can access the device.

## Left to the builder

- Exact passive values not fixed above (crystal load caps, LED resistors, regulator caps),
  per datasheets.
- Placement, routing, board outline within the limits above, ground pour strategy.
- Single vs. quad AND gates.
- Pin assignment of channel A pins to CH0–CH15 (keep it in order if routing allows).

## Decided behaviour

- Host disconnect / script exit / crash / PC sleep: outputs **keep their last state**
  (no watchdog). Only a power cycle or the software open sequence forces them low.
- Back-powering an unpowered target through its pins is accepted (no target sensing).

## User warnings to carry into the docs

- If the EVK is unpowered while an output is high, current flows into the EVK through
  its pin protection diodes (limited by the 220 Ω resistor).

- Selecting 5 V on a channel wired to a non-5 V-tolerant EVK pin will damage it; the
  board does not prevent this.
