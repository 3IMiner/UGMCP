<#
.SYNOPSIS
    Starts the NX MCP bridge inside a batch NX session (NX 2312 here).

.DESCRIPTION
    Runs examples/start_nx_bridge.py as a Python journal through NX's own
    run_journal.exe. NX boots headless, publishes .\state\bridge.json, then pumps
    bridge requests on the journal thread until the stop file appears.

    This is the batch path: NX has no GUI, one request at a time, and the Python
    thread gate must be forced open on builds the upstream project has not
    verified (it was verified on NX2506; this machine has NX 2312, so the
    override below is required).

    For an interactive NX session use the C# add-in instead - see
    build/gui-bridge/NxMcpGuiBridge.dll and docs\gui-bridge.md in the repo.

.EXAMPLE
    pwsh -File scripts\start-nx-bridge.ps1
    powershell -ExecutionPolicy Bypass -File scripts\start-nx-bridge.ps1 -NxRoot 'D:\Program Files\Siemens\NX2312'
#>
param(
    [string]$NxRoot = 'D:\Program Files\Siemens\NX2312',
    [string]$Workspace = (Join-Path (Split-Path -Parent $PSScriptRoot) 'workspace'),
    [string]$StateDirectory = (Join-Path (Split-Path -Parent $PSScriptRoot) 'state'),
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$journal = Join-Path $NxRoot 'NXBIN\run_journal.exe'
$script = Join-Path $repo 'examples\start_nx_bridge.py'
$stopFile = Join-Path $StateDirectory 'stop.flag'

foreach ($required in @($journal, $script)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Required file not found: $required" }
}
New-Item -ItemType Directory -Force -Path $Workspace, $StateDirectory | Out-Null
# A stale stop file would make the bridge quit on its first pump.
if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile -Force }

$env:NX_MCP_WORKSPACE = $Workspace
$env:NX_MCP_STATE_DIR = $StateDirectory
$env:NX_MCP_BRIDGE_STOP_FILE = $stopFile
# NX 2312 is not a build the upstream project verified for the Python bridge.
$env:NX_MCP_ALLOW_UNVERIFIED_PYTHON_BRIDGE = '1'
# Expose the legacy legacy tools (measure / journal / import) through the same
# bridge. Must match the sidecar's flags or the bridge refuses unknown commands.
$env:NX_MCP_ENABLE_EXPERIMENTAL = '1'
$env:NX_MCP_ENABLE_JOURNAL = '1'

Write-Host "NX journal : $journal"
Write-Host "Workspace  : $Workspace"
Write-Host "State dir  : $StateDirectory"
Write-Host "Stop file  : $stopFile"

if ($Check) {
    Write-Host "Check only; not starting NX."
    return
}

# NX writes informational lines to stderr. Under $ErrorActionPreference='Stop'
# that surfaces as NativeCommandError and aborts this script, which kills the
# bridge with it, so launch it detached and log both streams to files.
$logOut = Join-Path $StateDirectory 'bridge.log'
$logErr = Join-Path $StateDirectory 'bridge.error.log'
$process = Start-Process -FilePath $journal -ArgumentList @($script) `
    -RedirectStandardOutput $logOut -RedirectStandardError $logErr `
    -WindowStyle Hidden -PassThru
Write-Host "Started NX bridge (pid $($process.Id)); logs: $logOut"
