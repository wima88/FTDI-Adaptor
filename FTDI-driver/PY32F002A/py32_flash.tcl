# Puya PY32F0xx internal flash programming over SWD with stock OpenOCD 0.12.
# OpenOCD has no PY32 flash driver. This loads Puya's own CMSIS flash algorithm (the .FLM from
# the Puya DFP pack, the same code Keil/pyOCD run) into SRAM and calls its entry points.
# The algorithm handles the flash controller unlock and the factory timing registers.
#
#   openocd -f interface/rev2-ftdi.cfg -f PY32F002A/target.cfg -f PY32F002A/py32_flash.tcl \
#           -c init -c "py32_flash app.bin" -c shutdown
#
# Commands:  py32_flash <file.bin> [addr]   erase the sectors needed, program, read-back verify, reset
#            py32_backup <file.bin>         dump the whole flash to a file
#            py32_erase_all                 chip erase
#            py32_reset                     SYSRESETREQ (target runs)
#
# Algorithm files come from tools/flm2tcl.py. Default: PY32F0xx_20 (PY32F002Ax5, 20 KB).
# Pick another one with:  -c "set PY32_ALGO PY32F0xx_32"  before -f py32_flash.tcl

set PY32_DIR [file dirname [file normalize [info script]]]
if {![info exists PY32_ALGO]} { set PY32_ALGO PY32F0xx_20 }
source $PY32_DIR/algo/$PY32_ALGO.tcl

# SRAM layout (3 KB at 0x20000000; the core is halted, so all of it is ours)
set TRAP  0x20000000   ;# BKPT the algorithm returns to
set ALGO  0x20000010   ;# algorithm code + data
set BUF   0x20000400   ;# program buffer
set BUFSZ 0x400        ;# 1 KB = 8 pages per load_image
set STK   0x20000C00   ;# stack top (stack grows down to 0x20000800)
if {$ALGO + $ALGO_SIZE > $BUF} { error "flash algorithm too big for the SRAM layout" }

proc py32_slurp {path} {
    set f [open $path r]; fconfigure $f -translation binary; set d [read $f]; close $f
    return $d
}

proc py32_getreg {r} {
    regexp {:\s*(0x[0-9a-fA-F]+)} [capture "reg $r"] -> v
    return $v
}

# Call an algorithm entry point (offset from tools/flm2tcl.py) with up to 4 arguments; returns r0.
# While the flash controller is erasing/programming, the PY32 does not answer debug (AHB-AP)
# accesses: polling the core then fails and OpenOCD drops the target to "unknown" state, even
# though the algorithm finishes and halts on the BKPT. So: wait <wait_ms> before the first poll,
# and if a poll still lands in a busy window, re-examine the core and poll again.
proc py32_call {wait_ms off args} {
    set names {r0 r1 r2 r3}
    set i 0
    foreach a $args { reg [lindex $names $i] $a; incr i }
    reg r9 [expr {$::ALGO + $::ALGO_SB}]
    reg sp $::STK
    reg lr [expr {$::TRAP | 1}]
    reg xpsr 0x01000000
    reg pc [expr {($::ALGO + $off) & ~1}]
    resume
    if {$wait_ms > 0} { sleep $wait_ms }
    for {set try 0} {$try < 50} {incr try} {
        if {![catch {wait_halt 200}] && [py32.cpu curstate] eq "halted"} {
            return [expr {[py32_getreg r0]}]
        }
        catch {py32.cpu arp_examine}
        sleep 10
    }
    error [format "flash algorithm at +0x%x did not return (target state %s)" $off [py32.cpu curstate]]
}

proc py32_check {what st} {
    if {$st != 0} { error [format "%s failed: returned 0x%x" $what $st] }
}

# Init/UnInit function codes (CMSIS FlashOS): 1 erase, 2 program, 3 verify
proc py32_init {fnc}   { py32_check Init   [py32_call 0 $::ALGO_INIT $::FLASH_START 0 $fnc] }
proc py32_uninit {fnc} { py32_check UnInit [py32_call 0 $::ALGO_UNINIT $fnc] }

# Wait before the first poll (ms): sector erase ~4 ms, chip erase ~5 ms per sector, page program < 2 ms
set WAIT_ERASE_SECTOR 30
set WAIT_ERASE_CHIP   200
set WAIT_PROGRAM_PAGE 5

proc py32_prep {} {
    poll off                            ;# no background polling while the flash is busy
    halt 500
    reg primask 1                       ;# no interrupts while the algorithm runs
    mww $::TRAP 0xbe00be00              ;# BKPT #0
    load_image $::PY32_DIR/algo/$::PY32_ALGO.bin $::ALGO bin
    dump_image /tmp/py32_algo_check.bin $::ALGO $::ALGO_SIZE
    if {[py32_slurp $::PY32_DIR/algo/$::PY32_ALGO.bin] ne [py32_slurp /tmp/py32_algo_check.bin]} {
        error "flash algorithm did not load into SRAM correctly"
    }
    echo [format "%s: flash 0x%08x size 0x%x, page %d" $::ALGO_NAME $::FLASH_START $::FLASH_SIZE $::FLASH_PAGE]
}

proc py32_sector_size {} { return [lindex [lindex $::FLASH_SECTORS 0] 1] }

proc py32_flash {file {addr ""}} {
    if {$addr eq ""} { set addr $::FLASH_START }
    set len [file size $file]
    set off [expr {$addr - $::FLASH_START}]
    if {$off < 0 || $off + $len > $::FLASH_SIZE} {
        error [format "image 0x%08x +0x%x does not fit in flash" $addr $len]
    }
    py32_prep
    set sect [py32_sector_size]
    set first [expr {($off / $sect) * $sect}]
    set last  [expr {(($off + $len + $sect - 1) / $sect) * $sect}]
    echo [format "erase 0x%08x .. 0x%08x" [expr {$::FLASH_START + $first}] [expr {$::FLASH_START + $last}]]
    py32_init 1
    for {set s $first} {$s < $last} {incr s $sect} {
        py32_check EraseSector [py32_call $::WAIT_ERASE_SECTOR $::ALGO_ERASE_SECTOR [expr {$::FLASH_START + $s}]]
    }
    py32_uninit 1
    py32_init 2
    for {set p 0} {$p < $len} {incr p $::BUFSZ} {
        set n [expr {($len - $p) < $::BUFSZ ? ($len - $p) : $::BUFSZ}]
        set np [expr {(($n + $::FLASH_PAGE - 1) / $::FLASH_PAGE) * $::FLASH_PAGE}]
        mwb $::BUF $::FLASH_EMPTY $np
        load_image $file [expr {$::BUF - $p}] bin $::BUF $n
        for {set q 0} {$q < $np} {incr q $::FLASH_PAGE} {
            py32_check ProgramPage [py32_call $::WAIT_PROGRAM_PAGE $::ALGO_PROGRAM_PAGE \
                [expr {$addr + $p + $q}] $::FLASH_PAGE [expr {$::BUF + $q}]]
        }
        echo [format "  programmed 0x%08x +0x%x" [expr {$addr + $p}] $np]
    }
    py32_uninit 2
    echo "verify (read-back)..."
    dump_image /tmp/py32_readback.bin $addr $len
    if {[py32_slurp $file] ne [py32_slurp /tmp/py32_readback.bin]} { error "VERIFY FAILED: flash content differs from $file" }
    echo [format "verify OK: %d bytes identical" $len]
    py32_reset
}

proc py32_erase_all {} {
    py32_prep
    py32_init 1
    py32_check EraseChip [py32_call $::WAIT_ERASE_CHIP $::ALGO_ERASE_CHIP]
    py32_uninit 1
    echo "chip erased"
}

proc py32_backup {file} {
    halt 500
    dump_image $file $::FLASH_START $::FLASH_SIZE
    echo [format "saved flash 0x%08x +0x%x to %s" $::FLASH_START $::FLASH_SIZE $file]
}

proc py32_reset {} {
    echo "reset"
    mww 0xE000ED0C 0x05FA0004   ;# AIRCR SYSRESETREQ
    poll on
}
