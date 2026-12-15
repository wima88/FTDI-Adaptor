#!/bin/sh
# Flash an MCX-N947 (FRDM-MCXN947) through the rev2 FT2232H board (SWD).
#   ./flash.sh zephyr.bin|zephyr.elf [addr]   program (default 0x10000000 = CONFIG_FLASH_BASE_ADDRESS),
#                                             read-back verify, reset
#   ./flash.sh --probe                        halt + ROM FLASH_Init only (no writes), prints flash
#                                             geometry, then resets the target
# .elf/.hex are converted with arm-none-eabi-objcopy (image must start at addr).
set -e
d=$(cd "$(dirname "$0")" && pwd)
ocd() { openocd -f "$d/../interface/rev2-ftdi.cfg" -f "$d/target.cfg" -f "$d/mcxn_flash.tcl" -c init "$@" -c shutdown; }
case "$1" in
  ""|-h|--help) sed -n 2,7p "$0"; exit 2 ;;
  --probe) ocd -c "mcxn_prep" -c "mcxn_reset" ;;
  *)
    img=$(realpath "$1"); addr=${2:-0x10000000}
    case "$img" in
      *.elf|*.hex) bin=$(mktemp --suffix=.bin); arm-none-eabi-objcopy -O binary "$img" "$bin"; img=$bin ;;
    esac
    ocd -c "mcxn_flash $img $addr" ;;
esac
