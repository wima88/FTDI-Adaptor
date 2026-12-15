# MCX-N947 internal flash programming over SWD using the boot ROM flash API.
# OpenOCD 0.12 has no MCX-N flash driver; this calls the ROM's FLASH_* functions
# (API tree at 0x1303fc00, layout from MCUXpresso SDK romapi/flash/src/fsl_flash.c).
#
# Usage: ./flash.sh zephyr.bin   (or: openocd -f ../interface/rev2-ftdi.cfg -f target.cfg -f mcxn_flash.tcl -c init -c "mcxn_flash zephyr.bin 0x10000000" -c shutdown)

set ROM_TREE 0x1303fc00
set CFG      0x30000000   ;# flash_config_t (72 bytes), secure SRAM alias
set TRAP     0x30000100   ;# BKPT the ROM call returns to
set STK      0x30008000   ;# stack top for ROM calls
set BUF      0x30010000   ;# program buffer
set CHUNK    0x8000       ;# 32 KB per FLASH_Program call
set ERASE_KEY 0x6b65666c  ;# FOUR_CHAR_CODE('l','f','e','k')

proc rd32 {a} { return [lindex [read_memory $a 32 1] 0] }

proc getreg {r} {
    regexp {:\s*(0x[0-9a-fA-F]+)} [capture "reg $r"] -> v
    return $v
}

# flash_driver_interface_t word index: 1 init, 2 erase, 3 program, 4 verify_erase, 6 get_property
proc rom_fn {idx} {
    set drv [rd32 [expr {$::ROM_TREE + 0x10}]]
    return [rd32 [expr {$drv + 4 * $idx}]]
}

proc rom_call {fn args} {
    set names {r0 r1 r2 r3}
    set i 0
    foreach a $args { reg [lindex $names $i] $a; incr i }
    reg sp $::STK
    reg lr [expr {$::TRAP | 1}]
    reg xpsr 0x01000000
    reg pc [expr {$fn & ~1}]
    resume
    wait_halt 60000
    return [expr {[getreg r0]}]
}

proc check {what st} {
    if {$st != 0} { error [format "%s failed: status 0x%x (%d)" $what $st $st] }
}

# Blank (or invalid) flash: the boot ROM keeps core debug closed. Ask for a debug
# session through the NXP Debug Mailbox (AP2, IDR 0x002a0000): CSW 0x21 = resync +
# chip reset, then REQUEST 0x7 = START_DEBUG_SESSION.
proc mcxn_dm_start {} {
    echo "core not accessible: opening debug session via debug mailbox (AP2)"
    mcxn.dap apreg 2 0x0 0x21
    sleep 200
    catch {mcxn.dap dpreg 0x0}
    mcxn.dap apreg 2 0x4 0x7
    sleep 200
    mcxn.cm33 arp_examine
}

proc mcxn_prep {} {
    if {[catch {halt 500}]} {
        mcxn_dm_start
        halt 500
    }
    mww 0xE000ED94 0          ;# MPU off so SRAM is executable
    reg primask 1             ;# no interrupts
    mww $::TRAP 0xbe00be00    ;# BKPT #0
    for {set a $::CFG} {$a < $::CFG + 0x100} {incr a 4} { mww $a 0 }
    check FLASH_Init [rom_call [rom_fn 1] $::CFG]
    set ::BASE [rd32 [expr {$::CFG + 0}]]
    set ::SIZE [rd32 [expr {$::CFG + 4}]]
    set ::PAGE [rd32 [expr {$::CFG + 12}]]
    set ::SECT [rd32 [expr {$::CFG + 16}]]
    echo [format "flash: base 0x%08x size 0x%x page %d sector %d" $::BASE $::SIZE $::PAGE $::SECT]
}

proc mcxn_reset {} {
    mww 0xE000ED0C 0x05FA0004  ;# AIRCR SYSRESETREQ
}

# addr is the CPU address of the image (0x10000000 secure alias or 0x0)
proc mcxn_flash {file addr} {
    mcxn_prep
    set len [file size $file]
    set off [expr {($addr & 0x0fffffff) - ($::BASE & 0x0fffffff)}]
    set dst [expr {$::BASE + $off}]
    set elen [expr {(($len + $::SECT - 1) / $::SECT) * $::SECT}]
    echo [format "erase 0x%08x +0x%x" $dst $elen]
    check FLASH_Erase [rom_call [rom_fn 2] $::CFG $dst $elen $::ERASE_KEY]
    for {set p 0} {$p < $len} {incr p $::CHUNK} {
        set n [expr {($len - $p) < $::CHUNK ? ($len - $p) : $::CHUNK}]
        set np [expr {(($n + $::PAGE - 1) / $::PAGE) * $::PAGE}]
        mwb $::BUF 0xff $np
        load_image $file [expr {$::BUF - $p}] bin $::BUF $n
        check FLASH_Program [rom_call [rom_fn 3] $::CFG [expr {$dst + $p}] $::BUF $np]
        echo [format "  programmed 0x%08x +0x%x" [expr {$dst + $p}] $np]
    }
    # Verify by debugger read-back. Not verify_image: its CRC runs on the CPU, which reads
    # flash through the code cache and can see the previous image right after a re-flash.
    echo "verify (read-back)..."
    dump_image /tmp/mcxn_readback.bin $addr $len
    set f [open $file r]; fconfigure $f -translation binary; set want [read $f]; close $f
    set f [open /tmp/mcxn_readback.bin r]; fconfigure $f -translation binary; set got [read $f]; close $f
    if {$want ne $got} { error "VERIFY FAILED: flash content differs from $file" }
    echo [format "verify OK: %d bytes identical" $len]
    echo "reset"
    mcxn_reset
}

proc mcxn_erase {addr len} {
    mcxn_prep
    set dst [expr {$::BASE + (($addr & 0x0fffffff) - ($::BASE & 0x0fffffff))}]
    set elen [expr {(($len + $::SECT - 1) / $::SECT) * $::SECT}]
    echo [format "erase 0x%08x +0x%x" $dst $elen]
    check FLASH_Erase [rom_call [rom_fn 2] $::CFG $dst $elen $::ERASE_KEY]
}
