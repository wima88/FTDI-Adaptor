"""Host driver for the 16-channel USB GPIO board (FT2232H).

Channel A (MPSSE GPIO): ADBUS0-7 = CH0-7, ACBUS0-7 = CH8-15.
Channel B (async bit-bang): BDBUS7 = OUT_EN. Every output is ANDed with OUT_EN
on the board, so outputs stay low until enable() is called.

Open/close order is chosen so that it is safe even if a previous run crashed
with OUT_EN still high: channel B is reset (OUT_EN low) before channel A is touched.
"""

OUT_EN = 0x80  # BDBUS7
ALL_OUTPUTS = 0xFFFF


def _list_ft2232h():
    from pyftdi.ftdi import Ftdi
    return Ftdi.list_devices("ftdi://ftdi:2232h/1")


class UsbGpioBoard:
    """`serial` picks one board when several FT2232H devices (JTAG probes, ESP-Prog...) are attached.

    `list_devices` / `gpio_a` / `gpio_b` are injection points for tests.
    """

    def __init__(self, serial=None, url_a=None, url_b=None, gpio_a=None, gpio_b=None, list_devices=None):
        dev = f"ftdi://ftdi:2232h:{serial}" if serial else "ftdi://ftdi:2232h"
        self.serial = serial
        self.url_a, self.url_b = url_a or dev + "/1", url_b or dev + "/2"
        self._a, self._b = gpio_a, gpio_b
        self._list = list_devices if list_devices is not None else (None if gpio_a else _list_ft2232h)
        self._state = 0
        self._open = False

    def open(self):
        if self.serial is None and self._list is not None:
            found = self._list()
            if len(found) > 1:
                raise RuntimeError(f"{len(found)} FT2232H devices attached; pass serial= to pick the GPIO board "
                                   "(an unrelated FT2232H, e.g. a JTAG probe, would otherwise be driven)")
        if self._a is None or self._b is None:
            from pyftdi.gpio import GpioAsyncController, GpioMpssePort  # imported lazily: tests need no pyftdi
            self._a = self._a or GpioMpssePort()
            self._b = self._b or GpioAsyncController()
        # 1. channel B first: OUT_EN driven low, so nothing reaches the connector
        self._b.configure(self.url_b, direction=OUT_EN, initial=0x00)
        # 2. channel A: all 16 pins outputs, low
        self._a.configure(self.url_a, direction=ALL_OUTPUTS, initial=0x0000)
        self._state = 0
        self._open = True

    def _require_open(self):
        if not self._open:
            raise RuntimeError("board is not open; call open() first")

    def enable(self):
        """3. raise OUT_EN: outputs now follow the channel A pins."""
        self._require_open()
        self._b.write(OUT_EN)

    def disable(self):
        """Drop OUT_EN: all outputs go low; the channel A state is kept."""
        self._require_open()
        self._b.write(0x00)

    def write(self, mask):
        """Set all 16 outputs at once; bit n = CHn."""
        self._require_open()
        self._state = mask & ALL_OUTPUTS
        self._a.write(self._state)

    def set(self, ch, level):
        if not 0 <= ch <= 15:
            raise ValueError(f"channel {ch} out of range 0..15")
        bit = 1 << ch
        self.write(self._state | bit if level else self._state & ~bit)

    def close(self, keep_outputs=False):
        """Drop OUT_EN, release channel B, then channel A.

        keep_outputs=True leaves the outputs as they are (OUT_EN stays high) and closes
        both channels with freeze=True, so the FTDI is not reset to UART mode, whose
        idle-high TXD/RTS#/DTR# would otherwise glitch CH0/CH2/CH4 high.
        """
        if not self._open:
            return
        if keep_outputs:
            self._b.close(freeze=True)
            self._a.close(freeze=True)
        else:
            self._b.write(0x00)
            self._b.close()
            self._a.close()
        self._open = False

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()
