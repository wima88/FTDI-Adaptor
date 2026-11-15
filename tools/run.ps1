<#
.SYNOPSIS
  KiCad helper targets for the USB GPIO board.
.EXAMPLE
  powershell -File tools\run.ps1 sch     # regenerate the schematic from tools\gen_schematic.py
  powershell -File tools\run.ps1 erc     # ERC report -> build\erc.rpt
  powershell -File tools\run.ps1 pcb     # generate the placed PCB (refuses if the board exists)
  powershell -File tools\run.ps1 pcb -Force   # regenerate it anyway - discards hand placement/routing
  powershell -File tools\run.ps1 rules   # rewrite net classes / design rules only (safe on a routed board)
  powershell -File tools\run.ps1 drc     # DRC + schematic parity -> build\drc.rpt
  powershell -File tools\run.ps1 fab     # Gerbers + drill + BOM + PDF -> build\usb_gpio_board_jlcpcb.zip
  powershell -File tools\run.ps1 test    # full test suite
#>
param([Parameter(Mandatory = $true)][ValidateSet("sch", "erc", "pcb", "rules", "drc", "fab", "test")][string]$Target,
      [switch]$Force)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$KiCad = if ($env:KICAD_ROOT) { $env:KICAD_ROOT } else { "C:\Users\Wimansha\AppData\Local\Programs\KiCad\10.0" }
$Cli = Join-Path $KiCad "bin\kicad-cli.exe"
$KPy = Join-Path $KiCad "bin\python.exe"
$Build = Join-Path $Root "build"
$Sch = Join-Path $Root "usb_gpio_board.kicad_sch"
$Pcb = Join-Path $Root "usb_gpio_board.kicad_pcb"
New-Item -ItemType Directory -Force $Build | Out-Null

function Invoke-Cli { & $Cli @args; if ($LASTEXITCODE) { throw "kicad-cli $($args[0..1] -join ' ') failed ($LASTEXITCODE)" } }

switch ($Target) {
    "sch" { python (Join-Path $Root "tools\gen_schematic.py") $Root }
    "erc" { Invoke-Cli sch erc -o (Join-Path $Build "erc.rpt") $Sch; Get-Content (Join-Path $Build "erc.rpt") -Tail 12 }
    "pcb" {
        Invoke-Cli sch export netlist --format kicadsexpr -o (Join-Path $Build "usb_gpio_board.net") $Sch
        $GenArgs = @((Join-Path $Root "tools\gen_pcb.py"))
        if ($Force) { $GenArgs += "--force" }
        & $KPy @GenArgs
    }
    "rules" { & $KPy (Join-Path $Root "tools\gen_pcb.py") --rules-only }
    "drc" { Invoke-Cli pcb drc --schematic-parity --refill-zones -o (Join-Path $Build "drc.rpt") $Pcb; Get-Content (Join-Path $Build "drc.rpt") -Tail 12 }
    "fab" {
        if (-not (Select-String -Path $Pcb -Pattern "^\s*\(segment" -Quiet)) {
            Write-Warning "The board has no tracks yet - these files are NOT ready to order."
        }
        $Fab = Join-Path $Build "fab"
        Remove-Item -Recurse -Force $Fab -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force $Fab | Out-Null
        Invoke-Cli pcb export gerbers -o "$Fab\" --layers "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts" --subtract-soldermask $Pcb
        Invoke-Cli pcb export drill -o "$Fab\" --format excellon --excellon-units mm --generate-map --map-format gerberx2 $Pcb
        $Zip = Join-Path $Build "usb_gpio_board_jlcpcb.zip"
        Compress-Archive -Force -Path "$Fab\*" -DestinationPath $Zip
        Invoke-Cli sch export bom -o (Join-Path $Build "usb_gpio_board_bom.csv") --fields "Reference,Value,Footprint,`${QUANTITY}" --group-by "Value,Footprint" $Sch
        Invoke-Cli sch export pdf -o (Join-Path $Build "usb_gpio_board_schematic.pdf") $Sch
        Write-Host "Fabrication zip: $Zip"
    }
    "test" { Push-Location $Root; try { python -m unittest discover -s tests -v } finally { Pop-Location } }
}
