#!/bin/sh
# SWD + IO + UART at the same time (profile 1).
#   ./session.sh py32|mcxn947 [extra openocd args]
# OpenOCD owns channel A: gdb :3333, telnet :4444, Tcl :6666 (IO + flash commands).
#   IO:     tools/boardio.py status | set OUT0=1 | watch | selftest
#   flash:  echo 'py32_flash /full/path/app.bin' | nc -q1 localhost 4444
#           echo 'mcxn_flash /full/path/zephyr.bin 0x10000000' | nc -q1 localhost 4444
#   UART:   picocom -b 115200 /dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0 (channel B)
set -e
d=$(cd "$(dirname "$0")" && pwd)
case "$1" in
  py32|PY32F002A) t="$d/PY32F002A"; f="$t/py32_flash.tcl" ;;
  mcxn|mcxn947)   t="$d/mcxn947";   f="$t/mcxn_flash.tcl" ;;
  *) sed -n 2,9p "$0"; exit 2 ;;
esac
shift
exec openocd -f "$d/interface/rev2-ftdi.cfg" -f "$d/interface/rev2-io.cfg" -f "$t/target.cfg" -f "$f" "$@"
