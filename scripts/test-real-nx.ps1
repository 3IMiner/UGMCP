<#
.SYNOPSIS
    Runs the UGMCP Python batch real-NX acceptance against one installed Siemens NX.

.DESCRIPTION
    Steps: runtime probe journal, start examples/start_nx_bridge.py through NX
    run_journal.exe, run tests/test_real_nx*.py through the MCP stdio sidecar,
    stop the bridge, run the two-process restart acceptance, then start the bridge
    again to collect an evidence JSON. The NX installation is never modified.

.EXAMPLE
    pwsh -File scripts\test-real-nx.ps1 -NxRoot "D:\Program Files\Siemens\NX2312"
    pwsh -File scripts\test-real-nx.ps1 -NxRoot "D:\Program Files\Siemens\NX2412"
    pwsh -File scripts\test-real-nx.ps1 -NxRoot "D:\Program Files\Siemens\NX2412" -SkipRestart -SkipEvidence
#>
param(
    [Parameter(Mandatory = $true)][string]$NxRoot,
    [string]$Label,
    [int]$Iterations = 2,
    [int]$BridgeStartTimeoutSeconds = 150,
    [switch]$SkipRestart,
    [switch]$SkipEvidence,
    [string]$BuildRoot,
    [string]$RunPrefix
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $repo "pyproject.toml"))) { throw "Run from the UGMCP checkout: $repo" }
$journal = Join-Path $NxRoot "NXBIN\run_journal.exe"
if (-not (Test-Path -LiteralPath $journal)) { throw "run_journal.exe not found: $journal" }
if (-not $Label) { $Label = (Split-Path -Leaf $NxRoot) -replace "[^A-Za-z0-9]+", "-" }
if (-not $BuildRoot) { $BuildRoot = Join-Path $repo "build" }
if (-not $RunPrefix) { $RunPrefix = "$Label-" + (Get-Date -Format "yyyyMMdd-HHmmss") }
$root = Join-Path $BuildRoot "real-nx-$Label"
$ws = Join-Path $root "workspace"
$st = Join-Path $root "state"
New-Item -ItemType Directory -Force -Path $ws, $st | Out-Null
Get-ChildItem -LiteralPath $st -Force -ErrorAction SilentlyContinue | Remove-Item -Force -Recurse -ErrorAction SilentlyContinue
$stop = Join-Path $root "stop.txt"
Remove-Item -LiteralPath $stop -Force -ErrorAction SilentlyContinue
$probeOut = Join-Path $root "probe.json"
Remove-Item -LiteralPath $probeOut -Force -ErrorAction SilentlyContinue
$acceptXml = Join-Path $root "acceptance.xml"
$restartXml = Join-Path $root "restart.xml"
$evidenceOut = Join-Path $root "evidence.json"
Remove-Item -LiteralPath $acceptXml, $restartXml, $evidenceOut -Force -ErrorAction SilentlyContinue

$env:NX_MCP_WORKSPACE = $ws
$env:NX_MCP_STATE_DIR = $st
$env:NX_MCP_BRIDGE_STOP_FILE = $stop
$env:NX_MCP_ALLOW_UNVERIFIED_PYTHON_BRIDGE = "1"
$env:NX_MCP_REAL_NX = "1"
$env:NX_MCP_REAL_NX_RUN_PREFIX = "$RunPrefix-accept"
$env:NX_MCP_REAL_NX_ITERATIONS = "$Iterations"
$env:NX_RUN_JOURNAL = $journal
$env:NX_MCP_RUN_JOURNAL_SWITCHES = "[]"
$env:NX_MCP_PROBE_OUTPUT = $probeOut

function Wait-Descriptor {
    param([System.Diagnostics.Process]$Process, [int]$Seconds)
    $descriptor = Join-Path $st "bridge.json"
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path -LiteralPath $descriptor) { return $true }
        if ($Process.HasExited) { return $false }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Start-Bridge {
    $outLog = Join-Path $root "bridge-$([guid]::NewGuid().ToString("N").Substring(0, 8)).out.log"
    $errLog = Join-Path $root "bridge-err.log"
    Remove-Item -LiteralPath $errLog -Force -ErrorAction SilentlyContinue
    $script:Bridge = Start-Process -FilePath $journal `
        -ArgumentList (Join-Path $repo "examples\start_nx_bridge.py") `
        -PassThru -WindowStyle Hidden -RedirectStandardOutput $outLog -RedirectStandardError $errLog
    if (-not (Wait-Descriptor -Process $script:Bridge -Seconds $BridgeStartTimeoutSeconds)) {
        $tail = if (Test-Path -LiteralPath $errLog) { (Get-Content -LiteralPath $errLog -Tail 15 -ErrorAction SilentlyContinue) -join "`n" } else { "" }
        throw "NX bridge did not publish a descriptor. journal exit=$($script:Bridge.HasExited) code=$($script:Bridge.ExitCode)`n$tail"
    }
    $desc = Get-Content -LiteralPath (Join-Path $st "bridge.json") -Raw | ConvertFrom-Json
    Write-Host "  bridge online: NX $($desc.nx_version), pid $($desc.pid)"
}

function Stop-Bridge {
    if ($null -eq $script:Bridge) { return }
    New-Item -ItemType File -Force -Path $stop | Out-Null
    if (-not $script:Bridge.HasExited) { [void]$script:Bridge.WaitForExit(30000) }
    if (-not $script:Bridge.HasExited) { throw "NX bridge pid $($script:Bridge.Id) did not stop after the stop file" }
    $script:Bridge = $null
    $descriptor = Join-Path $st "bridge.json"
    $deadline = (Get-Date).AddSeconds(5)
    while ((Test-Path -LiteralPath $descriptor) -and ((Get-Date) -lt $deadline)) { Start-Sleep -Milliseconds 200 }
    if (Test-Path -LiteralPath $descriptor) { throw "bridge.json remained after the bridge stopped" }
    Remove-Item -LiteralPath $stop -Force -ErrorAction SilentlyContinue
}

function Invoke-Pytest {
    param([string[]]$PyTestArgs)
    Push-Location $repo
    try {
        & python -m pytest -q -p no:cacheprovider -m real_nx @PyTestArgs | Out-Host
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    return $code
}

$script:Bridge = $null
$acceptanceCode = 1
$restartCode = 0
$evidenceCode = 0
try {
    Write-Host "== [$Label] 1/4 runtime probe =="
    $probeProcess = Start-Process -FilePath $journal -ArgumentList (Join-Path $repo "examples\nx_runtime_probe.py") -PassThru -WindowStyle Hidden
    if (-not $probeProcess.WaitForExit(180000)) { throw "runtime probe journal timed out" }
    if (-not (Test-Path -LiteralPath $probeOut)) { throw "runtime probe wrote no JSON" }
    $probe = Get-Content -LiteralPath $probeOut -Raw | ConvertFrom-Json
    Write-Host "  NX $($probe.nx_version) build $($probe.nx_build), Python $($probe.python_version.Split(" ")[0]), git $($probe.git_commit.Substring(0, 7)) dirty=$($probe.git_dirty)"
    if ($probe.bridge_import_error) { throw "bridge import failed: $($probe.bridge_import_error)" }

    Write-Host "== [$Label] 2/4 acceptance through MCP =="
    Start-Bridge
    $acceptanceCode = Invoke-Pytest -PyTestArgs @(
        "tests/test_real_nx.py", "tests/test_real_nx_measurement.py", "tests/test_real_nx_modeling.py",
        "--junitxml=$acceptXml"
    )
    Stop-Bridge
    if ($acceptanceCode -ne 0) { throw "acceptance failed (pytest exit $acceptanceCode)" }

    if (-not $SkipRestart) {
        Write-Host "== [$Label] 3/4 two-process restart =="
        $env:NX_MCP_REAL_NX_RUN_PREFIX = "$RunPrefix-restart"
        $restartCode = Invoke-Pytest -PyTestArgs @(
            "tests/test_real_nx_restart.py::test_real_nx_client_reconnects_after_restart",
            "--junitxml=$restartXml"
        )
        if ($restartCode -ne 0) { throw "restart acceptance failed (pytest exit $restartCode)" }
    } else { Write-Host "  skipped (-SkipRestart)" }

    if (-not $SkipEvidence) {
        Write-Host "== [$Label] 4/4 runtime evidence =="
        $env:NX_MCP_REAL_NX_RUN_PREFIX = "$RunPrefix-accept"
        Start-Bridge
        Push-Location $repo
        try { & python -m nx_mcp.evidence --probe $probeOut --output $evidenceOut --bridge python_batch }
        finally { Pop-Location }
        $evidenceCode = $LASTEXITCODE
        Stop-Bridge
        if ($evidenceCode -ne 0) { throw "evidence collection failed (exit $evidenceCode)" }
    } else { Write-Host "  skipped (-SkipEvidence)" }

    Write-Host "== [$Label] PASSED =="
    Write-Host "  artifacts: $root"
    exit 0
}
catch {
    Write-Host "== [$Label] FAILED: $($_.Exception.Message) =="
    exit 1
}
finally {
    if ($script:Bridge -and -not $script:Bridge.HasExited) {
        New-Item -ItemType File -Force -Path $stop | Out-Null
        [void]$script:Bridge.WaitForExit(30000)
    }
}