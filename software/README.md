# USB GPIO board — host software

16 outputs (CH0–CH15) driven from Linux through the board's FT2232H, using
[pyftdi](https://eblot.github.io/pyftdi/).

## Setup (Linux)

```sh
pip install pyftdi
sudo cp 99-usb-gpio.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
sudo usermod -aG plugdev $USER     # log out/in afterwards
```

## Use

```sh
python3 gpio_demo.py walk          # walking one across CH0..CH15
python3 gpio_demo.py set 0x8001    # CH0 and CH15 high, held after exit
python3 gpio_demo.py off           # all outputs low
python3 gpio_demo.py walk --serial GPIO0001   # pick this board when several FT2232H are attached
```

If more than one FT2232H is connected (JTAG probes, ESP-Prog and similar often use one) and
no serial is given, `open()` refuses rather than driving the wrong device.

Each `set` call re-opens the board. The safe open order drops `OUT_EN` first, so
held outputs pulse low briefly before taking the new mask.

```python
from usb_gpio import UsbGpioBoard

with UsbGpioBoard() as board:   # open(): OUT_EN low, all pins low
    board.enable()              # outputs now follow the pins
    board.set(3, True)
    board.write(0x00FF)         # bit n = CHn
# leaving the block drops OUT_EN -> all outputs low
```

## Start-up and close order (why the driver does it this way)

On the board, every output is ANDed with `OUT_EN` (BDBUS7, pulled low by R1).
A blank FTDI starts in UART mode, where some channel-A pins idle **high**.
The gate keeps those highs away from your target.

1. Open/reset channel B **first**. `OUT_EN` drops, which is safe even if a previous run crashed with it high.
2. Open channel A and set all 16 pins as outputs = 0.
3. Drive `OUT_EN` high (`enable()`).

On close: drop `OUT_EN`, release channel B, then channel A.

`close(keep_outputs=True)` leaves the outputs as they are. It closes both channels with
`freeze=True`, so the FTDI is not reset back to UART mode, whose idle highs would otherwise
glitch CH0, CH2 and CH4.

If the script crashes or the PC sleeps, the outputs keep their last state; there is no watchdog.

## EEPROM (optional)

The board has a 93LC56B. A blank EEPROM works with the FTDI defaults (0403:6010).
To give each board its own serial number, use FTDI's FT_PROG (Windows) or
`ftdi_eeprom` / `pyftdi`'s `ftconf.py` (Linux). Then select a board by serial:
`ftdi://ftdi:2232h:<serial>/1`.

## Warnings

- Selecting **5V** on a channel wired to a non-5V-tolerant pin will damage that pin.
  The board does not prevent this.
- Fit only **one shunt** per channel jumper. Two shunts short two supply rails together.
- If the target is unpowered while an output is high, current flows into it through its
  pin protection diodes, limited by the 220 Ω series resistor.
