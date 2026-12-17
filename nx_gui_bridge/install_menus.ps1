<#
.SYNOPSIS
    Install the NX MCP application-module menus (yanxiu-style) into an NX tree.

.DESCRIPTION
    Deploys, under <NxRoot>\NXMCP :
      startup\definitions_nxmcp.btn   (GBK)
      startup\nxmcp_main_menu.men     (GBK)
      application\profiles\UG_APP_<APP>\rbn_nxmcp.rtb   (GBK)
      application\NxMcp{Connect,Disconnect,Details}.bmp
    and appends <NxRoot>\NXMCP to UGII\menus\custom_dirs.dat (idempotent).

    Sources are UTF-8 under .\menus; they are transcoded to GBK here, because
    NX reads .men/.btn/.rtb in the ANSI codepage. This script itself stays
    pure ASCII so it parses identically under any console codepage.

    Restart NX afterwards.
#>
[CmdletBinding()]
param(
    [string]$NxRoot = $env:UGII_BASE_DIR,
    [string]$SourceDir = (Join-Path $PSScriptRoot 'menus'),
    [string]$BinariesDir = (Join-Path $PSScriptRoot 'build'),
    [switch]$SkipBitmaps,
    [switch]$SkipBinaries,
    [switch]$SkipCustomDirs
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($NxRoot)) { throw 'NxRoot not given and UGII_BASE_DIR is not set.' }
if (-not (Test-Path (Join-Path $NxRoot 'UGII'))) { throw "Not an NX root (no UGII): $NxRoot" }

$Gbk = [System.Text.Encoding]::GetEncoding(936)
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$Custom = Join-Path $NxRoot 'NXMCP'
$Startup = Join-Path $Custom 'startup'
$Application = Join-Path $Custom 'application'
$Apps = @('UG_APP_GATEWAY', 'UG_APP_MODELING', 'UG_APP_DRAFTING', 'UG_APP_MANUFACTURING')

foreach ($d in @($Custom, $Startup, $Application)) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
}

function Write-Gbk {
    param([string]$Source, [string]$Target)
    $text = [System.IO.File]::ReadAllText($Source, $Utf8NoBom)
    [System.IO.File]::WriteAllText($Target, $text, $Gbk)
    Write-Host ("  {0}  ({1} bytes)" -f $Target, (Get-Item $Target).Length)
}

# ---------------------------------------------------------------- bitmaps ---
function New-Icon {
    param(
        [string]$Path,
        [scriptblock]$Glyph,
        [byte]$B, [byte]$G, [byte]$R
    )
    $N = 32
    $pixels = New-Object byte[] ($N * $N * 4)
    $radius = 6.0
    for ($y = 0; $y -lt $N; $y++) {
        for ($x = 0; $x -lt $N; $x++) {
            # rows are stored bottom-up
            $row = $N - 1 - $y
            $o = ($row * $N + $x) * 4

            # rounded-square mask
            $dx = [Math]::Max(0, [Math]::Abs($x - 15.5) - (15.5 - $radius))
            $dy = [Math]::Max(0, [Math]::Abs($y - 15.5) - (15.5 - $radius))
            $inside = ([Math]::Sqrt($dx * $dx + $dy * $dy) -le $radius)

            if ($inside) {
                $pixels[$o] = $B; $pixels[$o + 1] = $G; $pixels[$o + 2] = $R; $pixels[$o + 3] = 255
                if (& $Glyph $x $y) {
                    $pixels[$o] = 255; $pixels[$o + 1] = 255; $pixels[$o + 2] = 255; $pixels[$o + 3] = 255
                }
            }
        }
    }

    $ms = New-Object System.IO.MemoryStream
    $bw = New-Object System.IO.BinaryWriter($ms)
    $bw.Write([byte]0x42); $bw.Write([byte]0x4D)   # 'BM'
    $bw.Write([uint32](54 + $pixels.Length))
    $bw.Write([uint32]0)
    $bw.Write([uint32]54)
    $bw.Write([uint32]40)
    $bw.Write([int32]$N); $bw.Write([int32]$N)
    $bw.Write([uint16]1); $bw.Write([uint16]32)
    $bw.Write([uint32]0); $bw.Write([uint32]$pixels.Length)
    $bw.Write([int32]2835); $bw.Write([int32]2835)
    $bw.Write([uint32]0); $bw.Write([uint32]0)
    $bw.Write($pixels)
    $bw.Flush()
    [System.IO.File]::WriteAllBytes($Path, $ms.ToArray())
    $bw.Dispose(); $ms.Dispose()
    Write-Host ("  {0}  ({1} bytes)" -f $Path, (Get-Item $Path).Length)
}

if (-not $SkipBitmaps) {
    Write-Host 'Bitmaps:'
    $ring = {
        param($x, $y)
        $d = [Math]::Sqrt([Math]::Pow($x - 15.5, 2) + [Math]::Pow($y - 15.5, 2))
        ($d -le 9.5 -and $d -ge 6.0) -or ($d -le 3.0)
    }
    $slash = {
        param($x, $y)
        $d = [Math]::Sqrt([Math]::Pow($x - 15.5, 2) + [Math]::Pow($y - 15.5, 2))
        $ringHit = ($d -le 9.5 -and $d -ge 6.0)
        $slashHit = ([Math]::Abs(($x - 15.5) + ($y - 15.5)) -le 1.6 -and $d -le 11.0)
        $ringHit -or $slashHit
    }
    $info = {
        param($x, $y)
        $dot = [Math]::Sqrt([Math]::Pow($x - 15.5, 2) + [Math]::Pow($y - 9.0, 2)) -le 2.2
        $bar = ([Math]::Abs($x - 15.5) -le 1.8) -and ($y -ge 13 -and $y -le 23)
        $dot -or $bar
    }
    New-Icon -Path (Join-Path $Application 'NxMcpConnect.bmp')    -Glyph $ring  -B 68  -G 153 -R 0
    New-Icon -Path (Join-Path $Application 'NxMcpDisconnect.bmp') -Glyph $slash -B 60  -G 60  -R 205
    New-Icon -Path (Join-Path $Application 'NxMcpDetails.bmp')    -Glyph $info  -B 190 -G 110 -R 25
}

# -------------------------------------------------------------- binaries ---
if (-not $SkipBinaries) {
    Write-Host 'Binaries:'
    # NX resolves an ACTIONS <name>.dll token from the custom directory's
    # application\ folder, not from startup\. Every in-tree precedent
    # (NXHUMAN, SIMULATION\asmutilities, SIMULATION\materialseng,
    # SIMULATION\magnet) keeps the button DLLs in application\ and only the
    # .btn in startup\.
    $layout = @{
        'NxMcpGuiBridge.dll' = $Startup
        'NxMcpConnect.dll'    = $Application
        'NxMcpDisconnect.dll' = $Application
        'NxMcpDetails.dll'    = $Application
    }
    foreach ($name in $layout.Keys) {
        $src = Join-Path $BinariesDir $name
        if (-not (Test-Path -LiteralPath $src)) { throw "Missing build output: $src (run build.ps1 first)" }
        $dst = Join-Path $layout[$name] $name
        if (Test-Path -LiteralPath $dst) {
            # The add-in DLL is locked by the running NX session; only replace
            # a file whose bytes actually differ.
            $same = (Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash -eq
                    (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash
            if ($same) {
                Write-Host "  up to date  $dst"
                continue
            }
        }
        try {
            Copy-Item -LiteralPath $src -Destination $dst -Force -ErrorAction Stop
        }
        catch {
            throw ("Cannot replace " + $dst + ". Close NX completely and re-run install_menus.ps1. Original error: " + $_.Exception.Message)
        }
        Write-Host ("  {0}  ({1} bytes)" -f $dst, (Get-Item -LiteralPath $dst).Length)
    }
    # Pick up a DLL staged while NX was running. Only a byte-identical copy may
    # be staged; the installer never installs an unverified .new file.
    foreach ($staged in Get-ChildItem -LiteralPath $Startup -Filter '*.dll.new' -ErrorAction SilentlyContinue) {
        $target = Join-Path $Startup $staged.BaseName
        $source = Join-Path $BinariesDir $staged.BaseName
        if (-not (Test-Path -LiteralPath $target)) { continue }
        if (-not (Test-Path -LiteralPath $source)) { continue }
        $stagedHash = (Get-FileHash -LiteralPath $staged.FullName -Algorithm SHA256).Hash
        $sourceHash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
        if ($stagedHash -ne $sourceHash) {
            Write-Warning "  ignoring unverified staged file $($staged.FullName)"
            continue
        }
        Copy-Item -LiteralPath $staged.FullName -Destination $target -Force
        Remove-Item -LiteralPath $staged.FullName -Force
        Write-Host "  installed staged update $target"
    }

    # Drop DLLs left by the earlier "bridge in application\" layout: the bridge
    # must load ONCE from startup\, and button DLLs must not be in startup\.
    # A running NX holds them locked, so a failure here is not fatal - the
    # next run (after NX is closed) cleans them up.
    $strayApplicationBridge = Join-Path $Application 'NxMcpGuiBridge.dll'
    if (Test-Path -LiteralPath $strayApplicationBridge) {
        try {
            Remove-Item -LiteralPath $strayApplicationBridge -Force -ErrorAction Stop
            Write-Host "  removed stray $strayApplicationBridge"
        }
        catch {
            Write-Warning "  could not remove $strayApplicationBridge (in use?). Re-run with NX closed."
        }
    }
    foreach ($name in 'NxMcpConnect.dll', 'NxMcpDisconnect.dll', 'NxMcpDetails.dll') {
        $stray = Join-Path $Startup $name
        if (Test-Path -LiteralPath $stray) {
            try {
                Remove-Item -LiteralPath $stray -Force -ErrorAction Stop
                Write-Host "  removed stray $stray"
            }
            catch {
                Write-Warning "  could not remove $stray (in use?). Re-run this script with NX closed."
            }
        }
    }
}

# ------------------------------------------------------------ menu files ---
Write-Host 'Menu files:'
Write-Gbk (Join-Path $SourceDir 'definitions_nxmcp.btn') (Join-Path $Startup 'definitions_nxmcp.btn')
Write-Gbk (Join-Path $SourceDir 'nxmcp_main_menu.men')   (Join-Path $Startup 'nxmcp_main_menu.men')

foreach ($app in $Apps) {
    $profileDir = Join-Path $Application "profiles\$app"
    if (-not (Test-Path $profileDir)) { New-Item -ItemType Directory -Path $profileDir -Force | Out-Null }
    Write-Gbk (Join-Path $SourceDir 'rbn_nxmcp.rtb') (Join-Path $profileDir 'rbn_nxmcp.rtb')
}

# ----------------------------------------------------------- custom_dirs ---
if (-not $SkipCustomDirs) {
    $dat = Join-Path $NxRoot 'UGII\menus\custom_dirs.dat'
    if (-not (Test-Path $dat)) { throw "custom_dirs.dat not found: $dat" }
    $existing = [System.IO.File]::ReadAllText($dat)
    $entry = $Custom
    if ($existing -match [regex]::Escape($entry)) {
        Write-Host "custom_dirs.dat: already registered -> $entry"
    }
    else {
        # NX ships this file ReadOnly; clear the attribute for the append and
        # restore it afterwards so the tree is left exactly as it was found.
        $item = Get-Item -LiteralPath $dat -Force
        $wasReadOnly = $item.IsReadOnly
        if ($wasReadOnly) { $item.IsReadOnly = $false }
        try {
            $backup = "$dat.nxmcp-backup"
            if (-not (Test-Path $backup)) { Copy-Item -LiteralPath $dat -Destination $backup -Force }
            Write-Host "custom_dirs.dat: backup -> $backup"

            $bytes = [System.IO.File]::ReadAllBytes($dat)
            $tail = if ($bytes.Length -gt 0) { $bytes[$bytes.Length - 1] } else { 13 }
            $prefix = if ($tail -eq 10 -or $tail -eq 13) { '' } else { "`r`n" }
            $append = [System.Text.Encoding]::ASCII.GetBytes($prefix + $entry + "`r`n")
            $fs = [System.IO.File]::Open($dat, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write)
            try { $fs.Write($append, 0, $append.Length) } finally { $fs.Dispose() }
            Write-Host "custom_dirs.dat: appended -> $entry"
        }
        finally {
            if ($wasReadOnly) { (Get-Item -LiteralPath $dat -Force).IsReadOnly = $true }
        }
    }
}

Write-Host ''
Write-Host 'Installed. Restart NX to load the NX MCP menu.'
