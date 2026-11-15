import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "software"))

from usb_gpio import OUT_EN, UsbGpioBoard  # noqa: E402


class FakeGpio:
    """Records configure/write/close calls into a shared log."""

    def __init__(self, name, log):
        self.name, self.log = name, log

    def configure(self, url, **kw):
        self.log.append((self.name, "configure", kw.get("direction"), kw.get("initial")))

    def write(self, value):
        self.log.append((self.name, "write", value))

    def close(self, freeze=False):
        self.log.append((self.name, "close", "freeze") if freeze else (self.name, "close"))


def make():
    log = []
    return UsbGpioBoard(gpio_a=FakeGpio("A", log), gpio_b=FakeGpio("B", log)), log


class HostOrderTest(unittest.TestCase):
    def test_open_order_resets_enable_first(self):
        board, log = make()
        board.open()
        self.assertEqual(log[0], ("B", "configure", OUT_EN, 0x00))
        self.assertEqual(log[1], ("A", "configure", 0xFFFF, 0x0000))
        self.assertNotIn(("B", "write", OUT_EN), log)

    def test_enable_after_open(self):
        board, log = make()
        with self.assertRaises(RuntimeError):
            board.enable()
        board.open()
        board.enable()
        self.assertEqual(log[-1], ("B", "write", OUT_EN))

    def test_close_order(self):
        board, log = make()
        board.open()
        board.enable()
        del log[:]
        board.close()
        self.assertEqual(log, [("B", "write", 0x00), ("B", "close"), ("A", "close")])

    def test_close_keep_outputs_freezes_without_dropping_enable(self):
        board, log = make()
        board.open()
        board.enable()
        board.write(0x0005)
        del log[:]
        board.close(keep_outputs=True)
        self.assertEqual(log, [("B", "close", "freeze"), ("A", "close", "freeze")])

    def test_refuses_ambiguous_device(self):
        log = []
        board = UsbGpioBoard(gpio_a=FakeGpio("A", log), gpio_b=FakeGpio("B", log),
                             list_devices=lambda: ["FT1", "FT2"])
        with self.assertRaises(RuntimeError):
            board.open()
        self.assertEqual(log, [])  # nothing was touched

    def test_serial_selects_device(self):
        log = []
        board = UsbGpioBoard(serial="GPIO0001", gpio_a=FakeGpio("A", log), gpio_b=FakeGpio("B", log),
                             list_devices=lambda: ["FT1", "FT2"])
        board.open()
        self.assertEqual(board.url_a, "ftdi://ftdi:2232h:GPIO0001/1")
        self.assertEqual(board.url_b, "ftdi://ftdi:2232h:GPIO0001/2")

    def test_write_mask(self):
        board, log = make()
        board.open()
        board.write(0x18001)
        self.assertEqual(log[-1], ("A", "write", 0x8001))  # CH0 = bit 0 ... CH15 = bit 15

    def test_set_single_channel(self):
        board, log = make()
        board.open()
        board.set(3, True)
        board.set(15, True)
        board.set(3, False)
        self.assertEqual(log[-1], ("A", "write", 0x8000))
        with self.assertRaises(ValueError):
            board.set(16, True)


if __name__ == "__main__":
    unittest.main()
