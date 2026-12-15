#!/bin/sh
# Flash a PY32F002A through the rev2 FT2232H board (SWD).
#   ./flash.sh app.bin|app.elf|app.hex [addr]   program (default addr 0x08000000), verify, reset
#   ./flash.sh --backup out.bin                 dump the whole 20 KB flash
#   ./flash.sh --erase                          chip erase
# .elf/.hex are converted with arm-none-eabi-objcopy (image must start at the flash address).
set -e
d=$(cd "$(dirname "$0")" && pwd)
ocd() { openocd -f "$d/../interface/rev2-ftdi.cfg" -f "$d/target.cfg" -f "$d/py32_flash.tcl" -c init "$@" -c shutdown; }
case "$1" in
  ""|-h|--help) sed -n 2,6p "$0"; exit 2 ;;
  --backup) ocd -c "py32_backup $(realpath -m "${2:?output file}")" ;;
  --erase)  ocd -c "py32_erase_all" ;;
  *)
    img=$(realpath "$1"); addr=${2:-0x08000000}
    case "$img" in
      *.elf|*.hex) bin=$(mktemp --suffix=.bin); arm-none-eabi-objcopy -O binary "$img" "$bin"; img=$bin ;;
    esac
    ocd -c "py32_flash $img $addr" ;;
esac
